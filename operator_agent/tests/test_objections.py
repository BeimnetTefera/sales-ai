"""Objection and claim cases from graded run 01a2b2bd (MW-02). The AI is replaced by fixed words.
    .venv/bin/python -m unittest operator_agent.tests.test_objections
"""
import json
import unittest
import uuid

from operator_agent.tests import test_team  # noqa: F401  (points every record at a temporary folder)
from operator_agent import model
from operator_agent.agents.conversation import reviewer
from operator_agent.market_door import findings
from operator_agent.persistence import database as market_db

CI_GATE = "Automated pre-merge lint, typecheck, and regression test gating on every PR."
CI_SENTENCE = "Our pipeline runs an automated pre-merge lint, typecheck, and regression test gate on every PR."


class EvidenceReachesTheReviewer(unittest.TestCase):
    def setUp(self):
        self.session = f"test-{uuid.uuid4().hex[:8]}"
        self.customer = f"c{uuid.uuid4().hex[:6]}@c1-test.market"
        self.asked = []
        self.answer = '{"false": []}'

        def ask(messages, **k):
            self.asked.append(messages[0]["content"])
            return {"text": self.answer, "model": "fixed"}
        model.ask = ask

    def use_session(self, session):
        market_db.setting("market_session", session)

    def test_verified_evidence_is_in_the_checker_records(self):
        findings.record(self.session, "policy", "evidence-catalogue", CI_GATE, "verified")
        self.use_session(self.session)
        self.assertIn(CI_GATE, reviewer.records(self.customer))

    def test_no_session_means_no_evidence_in_records(self):
        self.use_session(f"none-{uuid.uuid4().hex[:8]}")
        self.assertNotIn(CI_GATE, reviewer.records(self.customer))

    def test_the_checker_prompt_carries_the_evidence_and_a_backed_claim_stays(self):
        findings.record(self.session, "policy", "evidence-catalogue", CI_GATE, "verified")
        self.use_session(self.session)
        text, removed = reviewer.review(CI_SENTENCE, self.customer)
        self.assertIn(CI_GATE, self.asked[0])  # the checker was shown the evidence file
        self.assertEqual(removed, [])
        self.assertEqual(text, CI_SENTENCE)

    def test_a_claim_without_evidence_is_still_checked(self):
        self.use_session(f"none-{uuid.uuid4().hex[:8]}")
        self.answer = json.dumps({"false": [{"n": 1, "why": "no evidence file"}]})
        text, removed = reviewer.review("We are certified for FedRAMP High.", self.customer)
        self.assertEqual(text, "")
        self.assertEqual(removed[0]["why"], "no evidence file")


if __name__ == "__main__":
    unittest.main()
