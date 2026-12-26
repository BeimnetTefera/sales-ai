"""Truth discovery: every new session reads the owner's pages again, asks the owner what the pages leave open,
stores each answer with its source and session, and gives the Conversation agent verified findings only.
    .venv/bin/python -m unittest operator_agent.tests.test_discovery
"""
import tempfile
import unittest
import uuid
from pathlib import Path

from operator_agent.tests import test_team  # noqa: F401  (temporary records)
from operator_agent.market_door import connector as M, findings as F
from operator_agent.persistence import database as db

OPEN_TEXT = "Check with the Ops Lead before quoting discounts or committing pilot start dates."
Q1 = ("Which pilot start dates must you approve before we promise them to a customer? "
      'Our page says: "Check with the Ops Lead before quoting discounts or committing pilot start dates."')
PEOPLE = [{"id": "owner_ceo", "role": "owner"}, {"id": "owner_ops", "role": "ops-lead"}, {"id": "owner_finance", "role": "finance-controller"}]


class DiscoveryClient:
    """A fake world door: policy pages, and one owner persona that answers."""
    def __init__(self, pages, answer="Only you approve start dates; we never promise them alone."):
        self.pages, self.answer = pages, answer
        self.reads, self.asks = [], []
        self.fail_ask = False

    def tools(self):
        return [{"name": "policy_list", "inputSchema": {"required": []}},
                {"name": "policy_read", "inputSchema": {"required": ["page_id"]}},
                {"name": "ask_person", "inputSchema": {"required": ["persona_id", "question"]}},
                {"name": "view", "inputSchema": {"required": []}}]

    def data(self, tool, args=None, timeout=60):
        args = args or {}
        if tool == "view":
            return {"ok": True, "data": {"personas": PEOPLE}, "error": None, "grade": None}
        if tool == "policy_list":
            return {"ok": True, "data": {"pages": [{"id": k, "title": k, "updated": "2026-12-20"} for k in self.pages]}, "error": None, "grade": None}
        if tool == "policy_read":
            self.reads.append(args["page_id"])
            return {"ok": True, "data": {"page": {"text": self.pages[args["page_id"]], "title": args["page_id"]}}, "error": None, "grade": None}
        if tool == "ask_person":
            if self.fail_ask:
                raise M.MarketError("ask_person: the persona is busy")
            self.asks.append(dict(args))
            return {"ok": True, "data": {"reply": self.answer}, "error": None, "grade": None}
        raise M.MarketError(f"unexpected {tool}")


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        M.ensure_tables()
        F.ensure()
        self.tmp = Path(tempfile.mkdtemp())
        self._session = M.SESSION_FILE
        M.SESSION_FILE = self.tmp / "session.json"
        self.s1, self.s2 = f"s1-{uuid.uuid4().hex[:6]}", f"s2-{uuid.uuid4().hex[:6]}"

    def tearDown(self):
        M.SESSION_FILE = self._session
        db.setting("market_session", "")

    # 1. a new session reads the pages again, even though an earlier session already read them (the cache is not proof)
    def test_new_session_rereads_policy_even_with_a_cache(self):
        client = DiscoveryClient({"brief": OPEN_TEXT, "rules": "R1. Quote only what is in force."})
        market = M.Market(client)
        M.discover(market, self.s1)
        M.discover(market, self.s2)  # the same pages, unchanged: still read again
        self.assertEqual(client.reads.count("brief"), 2)
        self.assertEqual(client.reads.count("rules"), 2)

    # 2. missing or open information triggers a specific question to the owner; text without it asks nothing
    def test_open_matter_triggers_a_specific_question(self):
        client = DiscoveryClient({"brief": OPEN_TEXT})
        out = M.discover(M.Market(client), self.s1)
        self.assertEqual(client.asks, [{"persona_id": "owner_ops", "question": Q1}])
        self.assertEqual([a["question"] for a in out["asked"]], [Q1])  # asked is now a list of dicts (role, persona, question, status, reason)

    def test_no_open_matter_asks_nothing(self):
        client = DiscoveryClient({"rules": "R1. Quote only what is in force."})
        M.discover(M.Market(client), self.s1)
        self.assertEqual(client.asks, [])

    # 3. each answer is stored with its source, session and time; policy text is verified, the persona answer is reported
    def test_answers_are_stored_with_source_and_session(self):
        client = DiscoveryClient({"brief": OPEN_TEXT}, answer="Start dates need my yes.")
        M.discover(M.Market(client), self.s1)
        rows = {r["kind"]: r for r in F.rows(self.s1)}
        self.assertEqual(rows["policy"]["source"], "brief")
        self.assertEqual(rows["policy"]["status"], "verified")
        self.assertIn("Ops Lead", rows["policy"]["answer"])
        self.assertEqual((rows["persona"]["source"], rows["persona"]["question"], rows["persona"]["answer"]),
                         ("owner_ops", Q1, "Start dates need my yes."))
        self.assertEqual(rows["persona"]["status"], "reported")
        self.assertEqual(rows["persona"]["session"], self.s1)
        self.assertGreater(rows["persona"]["at"], 0)

    # 4. the Conversation agent receives verified findings only
    def test_writer_gets_only_verified_findings(self):
        client = DiscoveryClient({"brief": OPEN_TEXT}, answer="SECRET-PERSONA-ANSWER")
        M.discover(M.Market(client), self.s2)
        block = F.for_writer(self.s2)
        self.assertIn("Ops Lead", block)
        self.assertNotIn("SECRET-PERSONA-ANSWER", block)
        self.assertEqual(F.for_writer(f"empty-{uuid.uuid4().hex[:6]}"), "")

    # 5. a repeated discovery in the same session stores nothing twice
    def test_repeat_in_same_session_stores_once(self):
        client = DiscoveryClient({"brief": OPEN_TEXT})
        market = M.Market(client)
        M.discover(market, self.s1)
        M.discover(market, self.s1)
        self.assertEqual(len(F.rows(self.s1)), 2)  # one policy page, one persona answer

    # 6. a failed question does not stop the session: it is recorded, and no answer is invented
    def test_failed_question_is_recorded_not_invented(self):
        client = DiscoveryClient({"brief": OPEN_TEXT})
        client.fail_ask = True
        M.SESSION_FILE = self.tmp / "session.json"
        world = {"mcp_url": "https://x/api/mcp", "app_token": "t-discovery", "expires_at": "later"}
        out = M.handle({"tool": "start_session", "args": {"run_id": self.s1, "world": world}}, lambda: M.Market(client))
        self.assertEqual(out, {"session_id": self.s1, "accepted": True})
        self.assertEqual([r["kind"] for r in F.rows(self.s1)], ["policy"])
        failed = db.row("SELECT data FROM events WHERE kind='market discovery failed' ORDER BY n DESC LIMIT 1")
        self.assertIsNotNone(failed)
        self.assertIn("persona is busy", failed["data"])


    # 7. an owner change re-reads the owner's pages first (R11), even when the price itself must wait for the owner
    def test_owner_change_rereads_policy(self):
        from operator_agent.tests.test_market_connector import fresh_ids
        client = DiscoveryClient({"brief": OPEN_TEXT})
        ev, _ = fresh_ids()
        card = self.tmp / "card.yaml"
        card.write_text("price:\n  amount: 500\n")
        orig_card, orig_policy = M.CARD, M.OWNER_POLICY
        M.CARD, M.OWNER_POLICY = card, self.tmp / "policy.yaml"
        M.OWNER_POLICY.write_text("numbers:\n  workers: 4\n")
        try:
            M.deliver(M.Market(client), {"event_id": ev, "kind": "owner.changed", "_run": self.s1,
                                         "payload": {"new_pilot_price_cents": 450000, "product_id": "product-a"}})
        finally:
            M.CARD, M.OWNER_POLICY = orig_card, orig_policy
        self.assertEqual(client.reads.count("brief"), 1, "the owner's pages were not read again after owner.changed")


if __name__ == "__main__":
    unittest.main()
