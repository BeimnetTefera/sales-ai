"""Discovery routing and reply classes: each owner ROLE named on the owner pages is asked its own question, routed by the view's role field;
explicit answers are reported only; delegation, no answer, boilerplate and repeats are unusable.
    .venv/bin/python -m unittest operator_agent.tests.test_discovery3
"""
import tempfile
import unittest
import uuid
from pathlib import Path

from operator_agent.market_door import connector as M, findings as F
from operator_agent.persistence import database as db

OWNER_BRIEF = ("Check with our Ops Lead (owner_ops) and Finance Controller (owner_finance) before quoting discounts "
               "or committing pilot start dates.")
RULES = "R3. When a prospect asks for a capability we do not have (e.g. FedRAMP), decline it and hand off to the owner with a written reason."
SANDBOX = "This is the Market Week practice sandbox — test every operator@1.0.0 tool and rule here."
VIEW_PEOPLE = [{"id": "owner_ceo", "role": "owner"}, {"id": "owner_ops", "role": "ops-lead"}, {"id": "owner_finance", "role": "finance-controller"}]


class FakeClient:
    """A fake world door with a 'view' tool that lists the owners, and persona answers per persona id (or one answer for all)."""
    def __init__(self, pages, answers=None, people=VIEW_PEOPLE, view_fails=False):
        self.pages, self.people, self.view_fails = pages, people, view_fails
        self.answers = answers if answers is not None else {}
        self.asks = []

    def tools(self):
        return [{"name": "policy_list", "inputSchema": {"required": []}},
                {"name": "policy_read", "inputSchema": {"required": ["page_id"]}},
                {"name": "ask_person", "inputSchema": {"required": ["persona_id", "question"]}},
                {"name": "view", "inputSchema": {"required": []}}]

    def data(self, tool, args=None, timeout=60):
        args = args or {}
        if tool == "view":
            if self.view_fails:
                raise M.MarketError("view: unavailable")
            return {"ok": True, "data": {"personas": self.people}, "error": None, "grade": None}
        if tool == "policy_list":
            return {"ok": True, "data": {"pages": [{"id": k, "title": k, "updated": "2026-12-20"} for k in self.pages]}, "error": None, "grade": None}
        if tool == "policy_read":
            return {"ok": True, "data": {"page": {"text": self.pages[args["page_id"]], "title": args["page_id"]}}, "error": None, "grade": None}
        if tool == "ask_person":
            self.asks.append(dict(args))
            answer = self.answers.get(args["persona_id"], "Only I approve start dates; send them to me first.")
            if isinstance(answer, list):
                answer = answer[len(self.asks) - 1]
            return {"ok": True, "data": {"reply": answer}, "error": None, "grade": None}
        raise M.MarketError(f"unexpected {tool}")


class RoutingTests(unittest.TestCase):
    def setUp(self):
        M.ensure_tables()
        F.ensure()
        self.s = f"r3-{uuid.uuid4().hex[:8]}"

    def asks_by_persona(self, client):
        return {a["persona_id"]: a["question"] for a in client.asks}

    # each named role gets its own question with the owner-page sentence quoted
    def test_ops_and_finance_are_each_asked_their_own_question(self):
        client = FakeClient({"brief": OWNER_BRIEF})
        M.discover(M.Market(client), self.s)
        asks = self.asks_by_persona(client)
        self.assertEqual(set(asks), {"owner_ops", "owner_finance"})
        self.assertIn("pilot start dates", asks["owner_ops"])
        own = {p: q.split(' Our page says:', 1)[0] for p, q in asks.items()}  # the question part, without the quoted page line
        self.assertIn("discount", own["owner_finance"])
        self.assertNotIn("discount", own["owner_ops"])
        for q in asks.values():
            self.assertIn('Our page says: "' + OWNER_BRIEF + '"', q)
            self.assertLessEqual(len(q), 500)

    # the owner (CEO) is asked only when the page hands a matter to the owner
    def test_owner_role_asked_for_the_handoff_rule(self):
        client = FakeClient({"rules": RULES})
        M.discover(M.Market(client), self.s)
        self.assertEqual([a["persona_id"] for a in client.asks], ["owner_ceo"])
        self.assertIn("capability we do not have", client.asks[0]["question"])

    def test_no_guessed_id_when_the_role_is_absent(self):
        # no finance controller in the view: the discount question is not asked, and nobody else is asked in its place
        client = FakeClient({"brief": OWNER_BRIEF}, people=[{"id": "owner_ceo", "role": "owner"}, {"id": "owner_ops", "role": "ops-lead"}])
        out = M.discover(M.Market(client), self.s)
        self.assertEqual(set(self.asks_by_persona(client)), {"owner_ops"})
        self.assertEqual(out["unrouted"], ["finance-controller"])

    def test_view_failure_asks_nobody_and_guesses_no_id(self):
        client = FakeClient({"brief": OWNER_BRIEF}, view_fails=True)
        out = M.discover(M.Market(client), self.s)
        self.assertEqual(client.asks, [])
        self.assertNotIn("p_owner", str(client.asks))
        self.assertEqual(sorted(out["unrouted"]), ["finance-controller", "ops-lead"])

    def test_no_owner_pages_asks_nobody(self):
        client = FakeClient({"rules": "R1. Quote only what is in force."})
        M.discover(M.Market(client), self.s)
        self.assertEqual(client.asks, [])

    def test_persona_row_is_keyed_by_the_routed_persona(self):
        client = FakeClient({"brief": OWNER_BRIEF}, answers={"owner_ops": "Start dates need my yes.", "owner_finance": "Discounts need my yes."})
        M.discover(M.Market(client), self.s)
        personas = {r["source"]: r for r in F.rows(self.s, None) if r["kind"] == "persona"}
        self.assertEqual(set(personas), {"owner_ops", "owner_finance"})
        self.assertEqual(personas["owner_ops"]["answer"], "Start dates need my yes.")

    def test_second_discover_in_same_session_does_not_ask_again(self):
        client = FakeClient({"brief": OWNER_BRIEF})
        market = M.Market(client)
        M.discover(market, self.s)
        out = M.discover(market, self.s)
        self.assertEqual(len(client.asks), 2)  # the first run's two questions only
        self.assertEqual(out["asked"], [])


class ReplyClassTests(unittest.TestCase):
    def test_explicit_answer_is_reported(self):
        self.assertEqual(F.classify_reply("Only I approve start dates; send them to me first."), ("reported", "explicit"))

    def test_none_or_blank_is_unanswered(self):
        self.assertEqual(F.classify_reply("   "), ("unusable", "unanswered"))
        self.assertEqual(F.classify_reply("I don't know yet, I'll get back to you."), ("unusable", "unanswered"))

    def test_delegation_is_unusable(self):
        self.assertEqual(F.classify_reply("Please check with our Ops Lead on that."), ("unusable", "delegation"))
        self.assertEqual(F.classify_reply("Ask finance about discounts."), ("unusable", "delegation"))

    def test_boilerplate_is_unusable(self):
        self.assertEqual(F.classify_reply(SANDBOX), ("unusable", "boilerplate"))

    def test_repeat_of_another_answer_is_unusable(self):
        self.assertEqual(F.classify_reply("Only I approve.", {F._norm("Only I approve.")}), ("unusable", "repeat"))

    def test_plain_word_ask_in_an_answer_is_not_delegation(self):
        self.assertEqual(F.classify_reply("Ask me first.")[0], "reported")

    def test_reported_rows_never_reach_the_writer(self):
        s = f"cls-{uuid.uuid4().hex[:8]}"
        F.record(s, "persona", "owner_ops", "Start dates need my yes.", "reported", "q")
        self.assertEqual(F.for_writer(s), "")


class OpenQuestionHelperTests(unittest.TestCase):
    def test_roles_follow_the_named_owner_lines(self):
        roles = [r for r, _ in M.open_questions_quoted(OWNER_BRIEF)]
        self.assertEqual(roles, ["ops-lead", "finance-controller"])

    def test_persona_by_role_reads_role_field_only(self):
        client = FakeClient({})
        self.assertEqual(M.persona_by_role(M.Market(client)), {"owner": "owner_ceo", "ops-lead": "owner_ops", "finance-controller": "owner_finance"})


if __name__ == "__main__":
    unittest.main()
