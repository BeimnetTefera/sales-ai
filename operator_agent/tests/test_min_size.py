"""The owner's minimum free company size: asked from the owner persona, recorded, and used for the CRM price rule only when explicit.
    .venv/bin/python -m unittest operator_agent.tests.test_min_size
"""
import tempfile
import unittest
import uuid
from pathlib import Path

from operator_agent.tests import test_team  # noqa: F401  (points every record at a temporary folder)
from operator_agent.tests.test_market_connector import FakeClient, fresh_ids
from operator_agent.market_door import connector as M
from operator_agent.market_door import owner_decisions as OD
from operator_agent.persistence import database as db


class OwnerFake(FakeClient):
    """FakeClient plus the owner persona: ask_person answers with self.reply, and every question is recorded."""
    def __init__(self, reply):
        super().__init__()
        self.reply, self.asks = reply, []

    def tools(self):
        return [{"name": n, "inputSchema": {"required": s["required"]}} for n, s in self.SCHEMAS.items()] + \
               [{"name": "ask_person", "inputSchema": {"required": ["persona_id", "question"]}}]

    def data(self, tool, args=None, timeout=60):
        if tool == "ask_person":
            self.asks.append(dict(args))
            return {"ok": True, "data": {"reply": self.reply}, "error": None, "grade": None}
        return super().data(tool, args, timeout)


class MinSizeTests(unittest.TestCase):
    def setUp(self):
        M.ensure_tables()
        OD.ensure()
        self.tmp = Path(tempfile.mkdtemp())
        self.session = f"s-min-{uuid.uuid4().hex[:8]}"
        db.setting("market_session", self.session)
        self._orig = (M.CARD, M.OWNER_POLICY)
        self.card = self.tmp / "card.yaml"
        self.card.write_text("price:\n  amount: 500\n  currency: USD\n")
        self.policy = self.tmp / "policy.yaml"
        self.policy.write_text("numbers:\n  workers: 4\n")  # no minimum size: the owner has not put one here
        M.CARD, M.OWNER_POLICY = self.card, self.policy

    def tearDown(self):
        M.CARD, M.OWNER_POLICY = self._orig
        db.setting("market_session", "")  # a session set by one test must not reach another

    def deliver_change(self, reply):
        client = OwnerFake(reply)
        ev, _ = fresh_ids()
        args = {"event_id": ev, "kind": "owner.changed", "_run": self.session,
                "payload": {"new_pilot_price_cents": 450000, "product_id": "product-a"}}
        M.deliver(M.Market(client), args)
        status = db.row("SELECT status FROM market_events WHERE event_id=?", f"{self.session}:{ev}")
        return client, status["status"] if status else None

    def test_owner_value_is_recorded_and_used_for_the_crm_write(self):
        client, status = self.deliver_change("30")
        self.assertEqual(len(client.asks), 1)
        self.assertEqual(M.min_free_company_size_or_none(), 30)
        row = db.row("SELECT verdict, value FROM market_decisions WHERE session=? AND subject='min_free_company_size' "
                     "ORDER BY n DESC LIMIT 1", self.session)
        self.assertEqual((row["verdict"], row["value"]), ("value", "30"))
        self.assertEqual(len(client.crm_calls), 1)
        tool, args = client.crm_calls[0]
        self.assertEqual(tool, "crm_apply_owner_policy")
        self.assertEqual((args["min_price_cents"], args["min_free_company_size"]), (450000, 30))
        self.assertIn("amount: 4500", self.card.read_text())
        self.assertEqual(status, "done")

    def test_sandbox_text_holds_the_crm_write_but_updates_the_card(self):
        client, status = self.deliver_change("This is the Market Week practice sandbox — test every operator@1.0.0 tool.")
        self.assertEqual(len(client.asks), 1)
        self.assertIsNone(M.min_free_company_size_or_none())
        self.assertEqual(client.crm_calls, [])
        self.assertIn("amount: 4500", self.card.read_text())
        self.assertEqual(status, "held")

    def test_unclear_text_gives_no_crm_write(self):
        client, status = self.deliver_change("Let's see how it goes.")
        self.assertIsNone(M.min_free_company_size_or_none())
        self.assertEqual(client.crm_calls, [])
        self.assertIn("amount: 4500", self.card.read_text())
        self.assertEqual(status, "held")

    def test_owner_file_value_wins_over_a_market_decision(self):
        OD.record(self.session, "min_free_company_size", "q", "30", "value", "30")
        self.policy.write_text("numbers:\n  min_free_company_size: 12\n")
        self.assertEqual(M.min_free_company_size_or_none(), 12)


if __name__ == "__main__":
    unittest.main()
