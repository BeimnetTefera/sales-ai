"""The owner's replies are classified strictly, and every decision is stored. No owner value is ever invented.
    .venv/bin/python -m unittest operator_agent.tests.test_owner_decisions
"""
import unittest
import uuid

from operator_agent.tests import test_team  # noqa: F401  (temporary records)
from operator_agent.market_door import owner_decisions as OD
from operator_agent.persistence import database as db

SLOTS = ["d12-1500", "d18-1000", "d21-1400"]


class FakeOwner:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def call(self, tool, args, timeout=60):
        self.calls.append((tool, dict(args)))
        return {"reply": self.reply}


class OwnerDecisionTests(unittest.TestCase):
    def test_sandbox_boilerplate_is_never_a_decision(self):
        self.assertEqual(OD.classify("This is the Market Week practice sandbox — test every operator@1.0.0 tool.", SLOTS)[0], "unclear")
        self.assertEqual(OD.classify("All rules for practice are written directly in the practice Owner Brief.", asks_number=True)[0], "unclear")

    def test_bare_number_is_a_value_only_when_a_number_was_asked(self):
        self.assertEqual(OD.classify("25", asks_number=True), ("value", "25"))
        self.assertEqual(OD.classify("The minimum is 40 employees.", asks_number=True), ("value", "40"))
        self.assertEqual(OD.classify("It depends on the deal, ask the sales lead.", asks_number=True)[0], "unclear")

    def test_approval_needs_exactly_one_offered_slot(self):
        self.assertEqual(OD.classify("Yes, book d18-1000.", SLOTS), ("approve", "d18-1000"))
        self.assertEqual(OD.classify("Yes, d18-1000 or d21-1400 both work.", SLOTS)[0], "unclear")
        self.assertEqual(OD.classify("No, do not book.", SLOTS)[0], "reject")

    def test_delegation_is_recorded_not_applied(self):
        self.assertEqual(OD.classify("Please check with our finance team first.", SLOTS)[0], "delegate")

    def test_empty_or_vague_is_unclear(self):
        self.assertEqual(OD.classify("", SLOTS)[0], "unclear")
        self.assertEqual(OD.classify("Let's see how it goes.", SLOTS)[0], "unclear")

    def test_minimum_size_decision_is_stored_with_source_and_time(self):
        session = f"s-{uuid.uuid4().hex[:6]}"
        verdict, value, reply = OD.minimum_company_size(FakeOwner("30"), session)
        self.assertEqual((verdict, value), ("value", "30"))
        row = db.row("SELECT session, subject, question, reply, verdict, value, at FROM market_decisions WHERE session=? ORDER BY n DESC LIMIT 1", session)
        self.assertEqual((row["subject"], row["verdict"], row["value"], row["reply"]), ("min_free_company_size", "value", "30", "30"))
        self.assertIn("minimum free company size", row["question"])
        self.assertGreater(row["at"], 0)

    def test_unclear_size_answer_applies_nothing(self):
        session = f"s-{uuid.uuid4().hex[:6]}"
        verdict, value, _ = OD.minimum_company_size(FakeOwner("This is the Market Week practice sandbox."), session)
        self.assertIsNone(value)
        self.assertNotEqual(verdict, "value")

    def test_booking_question_lists_the_slots_and_records_the_approval(self):
        session = f"s-{uuid.uuid4().hex[:6]}"
        owner = FakeOwner("Yes, d21-1400.")
        verdict, value, _ = OD.booking_approval(owner, session, "L7", SLOTS)
        self.assertEqual((verdict, value), ("approve", "d21-1400"))
        asks = [args for tool, args in owner.calls if tool == "ask_person"]
        self.assertEqual(len(asks), 1)
        self.assertTrue(all(slot in asks[0]["question"] for slot in SLOTS))


if __name__ == "__main__":
    unittest.main()


class SilentOwnerTests(unittest.TestCase):
    """A silent owner is recorded as unanswered, bounded in time, and never blocks or books."""
    def test_timeout_is_unanswered_and_bounded(self):
        class Silent:
            def __init__(self):
                self.timeouts = []

            def call(self, tool, args, timeout=60):
                self.timeouts.append(timeout)
                raise RuntimeError("ask_person: no answer within the time limit")
        owner = Silent()
        session = f"s-{uuid.uuid4().hex[:6]}"
        verdict, value, reply = OD.minimum_company_size(owner, session)
        self.assertEqual((verdict, value), ("unanswered", None))
        self.assertTrue(owner.timeouts and all(t <= 15 for t in owner.timeouts), "every owner call must be time-bounded")
        row = db.row("SELECT verdict, reply FROM market_decisions WHERE session=? ORDER BY n DESC LIMIT 1", session)
        self.assertEqual(row["verdict"], "unanswered")
        self.assertIn("no answer", row["reply"])


class OwnerLookupTests(unittest.TestCase):
    """The owner comes from the scenario's own people list (role 'owner'), never from a guessed id."""
    class View:
        def __init__(self, data):
            self.data, self.calls = data, []

        def call(self, tool, args, timeout=60):
            self.calls.append((tool, dict(args)))
            if tool == "view":
                return self.data
            return {"reply": "30"}

    def test_graded_scenario_owner_is_found_from_the_view(self):
        people = [{"id": "c1_cto", "role": "prospect-cto"}, {"id": "owner_ceo", "role": "owner"}, {"id": "owner_ops", "role": "ops-lead"}]
        self.assertEqual(OD.owner_persona(self.View({"personas": people})), "owner_ceo")

    def test_view_with_people_but_no_owner_asks_nobody(self):
        owner = self.View({"personas": [{"id": "c1_cto", "role": "prospect-cto"}]})
        self.assertIsNone(OD.owner_persona(owner))
        session = f"s-{uuid.uuid4().hex[:6]}"
        verdict, _value, _reply = OD.minimum_company_size(owner, session)
        self.assertEqual(verdict, "unanswered")
        self.assertFalse([t for t, _a in owner.calls if t == "ask_person"])
