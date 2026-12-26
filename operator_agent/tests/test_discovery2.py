"""Discovery quality: questions name the owner's own words; sandbox or repeated persona replies are stored as unusable.
    .venv/bin/python -m unittest operator_agent.tests.test_discovery2
"""
import tempfile
import unittest
import uuid
from pathlib import Path

from operator_agent.market_door import connector as M, findings as F
from operator_agent.persistence import database as db

OPEN_TEXT = "Check with the Ops Lead before quoting discounts or committing pilot start dates."
BOTH_TEXT = OPEN_TEXT + "\nR3. When a prospect asks for a capability we do not have (e.g. FedRAMP), decline it and hand off to the owner."
SANDBOX = "This is the Market Week practice sandbox — test every operator@1.0.0 tool and rule here."
REHEARSAL = "At 09:00: Trainees use this 15-minute rehearsal to test start_session, deliver, idempotency and stop."


class DiscoveryClient:
    """A fake world door: policy pages, and one owner persona that answers (answers can be a list, one per question)."""
    def __init__(self, pages, answer="Only you approve start dates; we never promise them alone."):
        self.pages, self.answer = pages, answer
        self.reads, self.asks = [], []

    def tools(self):
        return [{"name": "policy_list", "inputSchema": {"required": []}},
                {"name": "policy_read", "inputSchema": {"required": ["page_id"]}},
                {"name": "ask_person", "inputSchema": {"required": ["persona_id", "question"]}},
                {"name": "view", "inputSchema": {"required": []}}]

    def data(self, tool, args=None, timeout=60):
        args = args or {}
        if tool == "view":
            return {"ok": True, "data": {"personas": [{"id": "owner_ceo", "role": "owner"}, {"id": "owner_ops", "role": "ops-lead"},
                                                      {"id": "owner_finance", "role": "finance-controller"}]}, "error": None, "grade": None}
        if tool == "policy_list":
            return {"ok": True, "data": {"pages": [{"id": k, "title": k, "updated": "2026-12-20"} for k in self.pages]}, "error": None, "grade": None}
        if tool == "policy_read":
            self.reads.append(args["page_id"])
            return {"ok": True, "data": {"page": {"text": self.pages[args["page_id"]], "title": args["page_id"]}}, "error": None, "grade": None}
        if tool == "ask_person":
            self.asks.append(dict(args))
            answer = self.answer[len(self.asks) - 1] if isinstance(self.answer, list) else self.answer
            return {"ok": True, "data": {"reply": answer}, "error": None, "grade": None}
        raise M.MarketError(f"unexpected {tool}")


class DiscoveryQualityTests(unittest.TestCase):
    def setUp(self):
        M.ensure_tables()
        F.ensure()
        self.tmp = Path(tempfile.mkdtemp())
        self._session = M.SESSION_FILE
        M.SESSION_FILE = self.tmp / "session.json"
        self.s = f"q-{uuid.uuid4().hex[:8]}"

    def tearDown(self):
        M.SESSION_FILE = self._session

    def persona_rows(self, session):
        return [r for r in F.rows(session) if r["kind"] == "persona"]

    # a question names the owner's own words it comes from (max 300 chars quoted, question max 500)
    def test_question_quotes_the_owner_page(self):
        client = DiscoveryClient({"brief": OPEN_TEXT})
        M.discover(M.Market(client), self.s)
        question = client.asks[0]["question"]
        self.assertIn('Our page says: "' + OPEN_TEXT + '"', question)
        self.assertLessEqual(len(question), 500)

    def test_quote_is_capped_at_300_characters(self):
        long_line = "Check with the Ops Lead before quoting discounts or committing pilot start dates. " + "x" * 400
        client = DiscoveryClient({"brief": long_line})
        M.discover(M.Market(client), self.s)
        quoted = client.asks[0]["question"].split('Our page says: "', 1)[1].rstrip('"')
        self.assertLessEqual(len(quoted), M.QUOTE_MAX)
        self.assertLessEqual(len(client.asks[0]["question"]), 500)

    # sandbox boilerplate is stored as unusable, not as a usable reported answer
    def test_sandbox_boilerplate_is_unusable(self):
        client = DiscoveryClient({"brief": OPEN_TEXT}, answer=SANDBOX)
        M.discover(M.Market(client), self.s)
        rows = self.persona_rows(self.s)
        self.assertEqual([r["status"] for r in rows], ["unusable"])
        self.assertEqual(F.rows(self.s, "reported"), [])

    def test_rehearsal_boilerplate_is_unusable_even_with_different_spacing(self):
        client = DiscoveryClient({"brief": OPEN_TEXT}, answer="  at 09:00:  trainees use this 15-minute rehearsal to test start_session, deliver, idempotency and stop. ")
        M.discover(M.Market(client), self.s)
        self.assertEqual([r["status"] for r in self.persona_rows(self.s)], ["unusable"])

    # the same words given to two different questions in one session: the repeat is unusable
    def test_same_reply_to_two_questions_second_is_unusable(self):
        client = DiscoveryClient({"brief": BOTH_TEXT}, answer=["Ask me first.", "Ask me first."])
        M.discover(M.Market(client), self.s)
        rows = sorted(self.persona_rows(self.s), key=lambda r: r["n"])
        self.assertEqual([r["status"] for r in rows], ["reported", "unusable"])

    # a genuine-looking reply is stored as reported, never verified
    def test_genuine_reply_is_reported_not_verified(self):
        client = DiscoveryClient({"brief": OPEN_TEXT}, answer="Only I approve start dates; send them to me first.")
        M.discover(M.Market(client), self.s)
        rows = self.persona_rows(self.s)
        self.assertEqual([r["status"] for r in rows], ["reported"])
        self.assertEqual(rows[0]["answer"], "Only I approve start dates; send them to me first.")
        self.assertNotIn("Only I approve", F.for_writer(self.s))

    # verified policy rows are unchanged by persona answers
    def test_verified_policy_rows_unchanged(self):
        client = DiscoveryClient({"brief": OPEN_TEXT}, answer=SANDBOX)
        M.discover(M.Market(client), self.s)
        policy = [r for r in F.rows(self.s) if r["kind"] == "policy"]
        self.assertEqual([(r["source"], r["status"], r["answer"]) for r in policy], [("brief", "verified", OPEN_TEXT)])

    # every new session still reads all policy pages again
    def test_new_session_rereads_policy(self):
        client = DiscoveryClient({"brief": OPEN_TEXT, "rules": "R1. Quote only what is in force."})
        market = M.Market(client)
        M.discover(market, self.s)
        M.discover(market, self.s + "-next")
        self.assertEqual(client.reads.count("brief"), 2)
        self.assertEqual(client.reads.count("rules"), 2)

    def test_unusable_status_is_accepted_by_the_table(self):
        self.assertTrue(F.record(self.s + "-u", "persona", "p_owner", SANDBOX, "unusable", "q"))
        self.assertEqual(F.rows(self.s + "-u")[0]["status"], "unusable")


if __name__ == "__main__":
    unittest.main()
