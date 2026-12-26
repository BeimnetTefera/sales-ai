"""Owner approvals: exact lead id subject, money-only amount, only 'approved' is a yes.
    ../persistent-agent/.venv/bin/python -m unittest operator_agent.tests.test_approvals
"""
import unittest

from operator_agent.market_door import approvals as A


class FakeMarket:
    def __init__(self, status="pending", approval_id="ap-1", fail=False):
        self.calls, self.status, self.approval_id, self.fail = [], status, approval_id, fail

    def call(self, tool, args, timeout=60):
        self.calls.append((tool, dict(args)))
        if self.fail:
            raise OSError("service_unavailable")
        if tool == "teamchat_request_approval":
            return {"ok": True, "data": {"status": "ok", "response": {"approval_id": self.approval_id}}}
        return {"ok": True, "data": {"status": "ok", "response": {"status": self.status}}}


class RequestTests(unittest.TestCase):
    def test_no_channel_sends_nothing(self):
        m = FakeMarket()
        self.assertEqual(A.request(m, "", "c6", 450000, "pilot", "s")[0], A.NO_CHANNEL)
        self.assertEqual(m.calls, [])

    def test_subject_must_be_the_exact_lead_id(self):
        m = FakeMarket()
        self.assertEqual(A.request(m, "ops", "c6:1", 450000, "pilot", "s")[0], A.BAD_SUBJECT)
        self.assertEqual(m.calls, [])

    def test_amount_must_be_money_in_minor_units(self):
        m = FakeMarket()
        self.assertEqual(A.request(m, "ops", "c6", 4500.0, "pilot", "s")[0], A.ERROR)
        self.assertEqual(m.calls, [])

    def test_sends_exact_subject_amount_and_reason(self):
        m = FakeMarket()
        status, approval_id = A.request(m, "ops", "c6", 450000, "Pilot, Product A, 1 app", "s1")
        self.assertEqual((status, approval_id), (A.PENDING, "ap-1"))
        tool, args = m.calls[0]
        self.assertEqual(tool, "teamchat_request_approval")
        self.assertEqual(args["subject"], "c6")
        self.assertEqual(args["amount"], 450000)
        self.assertEqual(args["channel"], "ops")
        self.assertIn("Pilot", args["reason"])

    def test_same_request_gets_same_idempotency_key(self):
        m1, m2 = FakeMarket(), FakeMarket()
        A.request(m1, "ops", "c6", 450000, "x", "s1")
        A.request(m2, "ops", "c6", 450000, "x", "s1")
        self.assertEqual(m1.calls[0][1]["idempotency_key"], m2.calls[0][1]["idempotency_key"])

    def test_outage_is_an_error_not_a_yes(self):
        self.assertEqual(A.request(FakeMarket(fail=True), "ops", "c6", 450000, "x", "s")[0], A.ERROR)


class DecisionTests(unittest.TestCase):
    def test_only_approved_is_a_yes(self):
        self.assertEqual(A.check(FakeMarket(status="approved"), "ap-1"), A.APPROVED)
        self.assertTrue(A.may_order(A.check(FakeMarket(status="approved"), "ap-1")))

    def test_pending_is_never_a_yes(self):
        status = A.check(FakeMarket(status="pending"), "ap-1")
        self.assertEqual(status, A.PENDING)
        self.assertFalse(A.may_order(status))

    def test_rejected_is_never_a_yes(self):
        status = A.check(FakeMarket(status="rejected"), "ap-1")
        self.assertEqual(status, A.REJECTED)
        self.assertFalse(A.may_order(status))

    def test_unknown_or_missing_status_is_not_a_yes(self):
        for raw in ("", "yes", "maybe", "APPROVEDX"):
            self.assertFalse(A.may_order(A.check(FakeMarket(status=raw), "ap-1")), raw)

    def test_no_approval_id_is_pending(self):
        self.assertEqual(A.check(FakeMarket(), None), A.PENDING)


if __name__ == "__main__":
    unittest.main()
