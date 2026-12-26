"""End-to-end wiring of the mail branch of market_door/connector.py deliver(): owner decision -> one booking (or none) -> customer message.
The market is a fake that answers in the real envelope shape. The AI is stubbed (connector.arrive returns a fixed answer).
    .venv/bin/python -m unittest operator_agent.tests.test_wiring
"""
import unittest
import uuid

from operator_agent.tests import test_team  # noqa: F401  (points every record at a temporary folder)
from operator_agent.market_door import calendar as CAL, connector as M
from operator_agent.persistence import chats, database as db

SLOTS = ["d18-1000", "d21-1400"]
BODY = "Ready to book a call and order Product A pilot for week-2."


class FakeMarket:
    """The market door: the tools we use, in the envelope {ok, data, error, grade}."""
    SCHEMAS = {
        "calendar_list_slots": {"required": ["owner"]},
        "calendar_list_bookings": {"required": []},
        "calendar_book_call": {"required": ["lead_id", "slot", "attendees", "idempotency_key"]},
        "ask_person": {"required": ["persona_id", "question"]},
        "teamchat_request_approval": {"required": ["channel", "subject", "amount", "reason", "idempotency_key"]},
        "teamchat_get_approval": {"required": ["approval_id"]},
        "world_channel_send": {"required": ["channel_id", "idempotency_key"]},
        "world_channel_list": {"required": []},
        "policy_list": {"required": []},
        "crm_upsert_lead": {"required": []},
        "crm_record_opt_out": {"required": []},
    }
    CHANNELS = [
        {"id": "company_email", "kind": "comms/email", "owner": "component:brand_growth", "handle": "sales@ourcompany.example"},
        {"id": "cto_email", "kind": "comms/email", "owner": "person:cto", "handle": "cto@customer.example"},
    ]

    def __init__(self, decision):
        self.decision = decision  # what the owner's approval reads back as: approved, rejected or pending
        self.calls = []          # every tool call, in order
        self.book_calls = []     # calendar_book_call args only
        self.sends = []          # world_channel_send args only

    def tools(self):
        return [{"name": k, "inputSchema": v} for k, v in self.SCHEMAS.items()]

    def data(self, tool, args=None, timeout=60):
        args = dict(args or {})
        self.calls.append((tool, args))
        ok = lambda data: {"ok": True, "data": data, "error": None, "grade": None}
        if tool == "calendar_list_slots":
            return ok({"slots": list(SLOTS)})
        if tool == "teamchat_request_approval":
            self.approvals_requested = getattr(self, "approvals_requested", []) + [args]
            return ok({"approval_id": f"ap-{args['subject']}"})
        if tool == "teamchat_get_approval":
            return ok({"status": self.decision})
        if tool == "calendar_book_call":
            self.book_calls.append(args)
            return ok({"booked": True})
        if tool == "calendar_list_bookings":
            return ok({"bookings": []})
        if tool == "world_channel_send":
            self.sends.append(args)
            return ok({"sent": True})
        if tool == "world_channel_list":
            return ok({"channels": self.CHANNELS})
        if tool == "policy_list":
            return ok({"pages": []})
        if tool in ("crm_upsert_lead", "crm_record_opt_out"):
            return ok({"recorded": True})
        raise AssertionError(f"unexpected market tool {tool}")


class MailWiringTests(unittest.TestCase):
    def setUp(self):
        M.ensure_tables()
        self._saved_arrive = M.arrive
        M.arrive = lambda email, event_id, text: {"reply": "ok"}  # the AI is not run

    def tearDown(self):
        M.arrive = self._saved_arrive
        db.setting("market_session", "")

    def _deliver(self, decision):
        uid = uuid.uuid4().hex[:10]
        event_id = f"ev-{uid}"
        lead = f"L{uid}"
        run = f"{uuid.uuid4()}-x"
        args = {"event_id": event_id, "kind": "mail.received", "_run": run,
                "payload": {"lead_id": lead, "from_person": "cto", "body": BODY}}
        market = FakeMarket(decision)
        M.deliver(M.Market(market), args)
        email = M.person_email(args["payload"], run)
        # the owner's decision is read back on a later tick of the same run
        M.deliver(M.Market(market), {"event_id": f"tick-{uid}", "kind": "tick", "_run": run, "payload": {}})
        return event_id, lead, email, market

    def _booking_message(self, email, event_id, prefix="booking-ap-"):
        """prefix booking-ap- = the owner's outcome read back on a tick; booking-<event> = the mail's own answer."""
        found = [m for m in chats.everything(email) if str(m.get("id", "")).startswith(prefix)]
        self.assertEqual(len(found), 1, "exactly one booking message for this outcome")
        self.assertEqual(found[0]["from"], "sales")
        return found[0]["text"]

    def test_approved_books_once_and_confirms(self):
        event_id, lead, email, market = self._deliver("approved")
        self.assertEqual(len(market.book_calls), 1)
        self.assertEqual(market.book_calls[0]["slot"], "d18-1000")
        self.assertEqual(market.book_calls[0]["lead_id"], lead)
        self.assertEqual(market.book_calls[0]["idempotency_key"], CAL.idempotency_key(lead, "d18-1000"))
        self.assertIn("booked for d18-1000", self._booking_message(email, event_id))

    def test_pending_books_nothing_and_says_so(self):
        event_id, _lead, email, market = self._deliver("pending")
        self.assertEqual(market.book_calls, [])
        text = self._booking_message(email, event_id, prefix=f"booking-{event_id}")
        self.assertIn("nothing is booked yet", text.lower())
        self.assertNotIn("booked for", text.lower())

    def test_rejected_books_nothing_and_says_so(self):
        event_id, _lead, email, market = self._deliver("rejected")
        self.assertEqual(market.book_calls, [])
        text = self._booking_message(email, event_id)
        self.assertIn("declined", text.lower())
        self.assertNotIn("booked for", text.lower())


if __name__ == "__main__":
    unittest.main()
