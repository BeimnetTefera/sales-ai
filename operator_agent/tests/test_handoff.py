"""Owner handoff for an unsupported request: the customer id is correct, the CRM record is stage handed_to_owner with a reason.
    .venv/bin/python -m unittest operator_agent.tests.test_handoff
"""
import uuid
import unittest

from operator_agent.tests import test_team  # noqa: F401  (temporary records)
from operator_agent.tests.test_market_connector import FakeClient
from operator_agent.market_door import connector as M
from operator_agent.agents.conversation import capability as C
from operator_agent.persistence import customers, database as db
from operator_agent.policies import inbox

AIR = "Do you support air-gapped on-prem deployment for our company? Please answer yes or no and explain."


class HandoffClient(FakeClient):
    SCHEMAS = {**FakeClient.SCHEMAS,
               "crm_upsert_lead": {"required": ["lead_id", "stage", "reason", "idempotency_key"]}}

    def __init__(self):
        super().__init__()
        self.upserts = []

    def data(self, tool, args=None, timeout=60):
        if tool == "crm_upsert_lead":
            self.upserts.append(dict(args))
            return {"ok": True, "data": {"lead_id": args["lead_id"], "stage": args["stage"]}, "error": None, "grade": None}
        return super().data(tool, args, timeout)


class HandoffTests(unittest.TestCase):
    def setUp(self):
        M.ensure_tables()
        self.client = HandoffClient()
        self.market = M.Market(self.client)
        self.lead = f"l{uuid.uuid4().hex[:6]}"
        self.email = f"cto@{self.lead}.market"
        db.run("INSERT OR REPLACE INTO market_people (email,lead_id,person_id) VALUES (?,?,?)", self.email, self.lead, "cto")

    # 1. the owner item belongs to the customer's record, not to a record named after the message
    def test_handoff_uses_the_customer_id(self):
        names = C.hand_off(self.email, AIR)
        self.assertEqual(names, ["on-prem or air-gapped deployment"])
        cust = customers.find(self.email)
        row = db.row("SELECT customer_id, text FROM inbox WHERE kind='unsupported_request' AND ref=? AND customer_id=?",
                     names[0], cust["id"])
        self.assertIsNotNone(row, "the handoff is not on this customer's record")
        self.assertIsNone(db.row("SELECT 1 AS x FROM customers WHERE email=?", AIR.lower()), "a customer was created from the message text")

    # 2. the CRM record: stage handed_to_owner, keyed by the lead id, with a reason that names the requirement
    def test_crm_stage_is_handed_to_owner_with_a_reason(self):
        C.hand_off(self.email, AIR)
        M.crm_handoffs(self.market, self.email, "s-test")
        self.assertEqual(len(self.client.upserts), 1)
        up = self.client.upserts[0]
        self.assertEqual(up["lead_id"], self.lead)
        self.assertNotIn("@", up["lead_id"], "the CRM must get the lead id, never an email")
        self.assertEqual(up["stage"], "handed_to_owner")
        self.assertIn("air-gapped", up["reason"])
        self.assertIn("R3", up["reason"])

    # 3. one CRM write per customer and requirement, even when the event is handled again
    def test_crm_write_is_not_repeated(self):
        C.hand_off(self.email, AIR)
        M.crm_handoffs(self.market, self.email, "s-test")
        M.crm_handoffs(self.market, self.email, "s-test")
        self.assertEqual(len(self.client.upserts), 1)

    # 4. the full path: a delivered air-gapped question ends with the owner item and the CRM stage
    def test_delivery_writes_the_handoff_to_the_crm(self):
        ev = f"p3-{uuid.uuid4().hex[:6]}"
        M.arrive = lambda email, eid, text: (C.hand_off(email, text) and {"reply": "declined"})
        M.deliver(self.market, {"event_id": ev, "kind": "mail.received", "_run": "aaaa1111-0000-x",
                                "payload": {"lead_id": self.lead, "from_person": "cto", "body": AIR, "subject": "s"}})
        self.assertTrue(any(u["stage"] == "handed_to_owner" for u in self.client.upserts))


class TickTests(unittest.TestCase):
    # a day marker is acknowledged as done, not left held
    def test_tick_is_done(self):
        from operator_agent.tests.test_market_connector import FakeClient
        ev = f"tick-{uuid.uuid4().hex[:6]}"
        M.deliver(M.Market(FakeClient()), {"event_id": ev, "kind": "tick", "_run": "tick-test-1111", "payload": {"day": 5, "note": "wrap-up"}})
        self.assertEqual(db.row("SELECT status FROM market_events WHERE event_id=?", f"tick-test-1111:{ev}")["status"], "done")


if __name__ == "__main__":
    unittest.main()
