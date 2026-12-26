"""Focused, offline tests for the discovery-call booking path (operator_agent/market_door/calendar.py).
A fake market answers the three calendar tools. The schemas are the ones the market listed; the owner id is unverified.
    .venv/bin/python -m unittest operator_agent.tests.test_calendar
"""
import unittest

from operator_agent.market_door import calendar as C
from operator_agent.market_door.connector import Market, MarketError


class FakeClient:
    SCHEMAS = {
        "calendar_list_slots": {"required": ["owner"]},
        "calendar_book_call": {"required": ["lead_id", "slot", "attendees", "idempotency_key"]},
        "calendar_list_bookings": {"required": []},
    }

    def __init__(self, slots=None, bookings=None, book=None):
        self.slots = slots if slots is not None else {"ok": True, "data": {"slots": ["2027-01-05T10:00Z"]}}
        self.bookings = bookings if bookings is not None else {"ok": True, "data": {"bookings": []}}
        self.book = book if book is not None else {"ok": True, "data": {"booked": True}}
        self.calls = []  # (tool, args)

    def tools(self):
        return [{"name": k, "inputSchema": v} for k, v in self.SCHEMAS.items()]

    def data(self, tool, args=None, timeout=60):
        args = args or {}
        self.calls.append((tool, dict(args)))
        if tool == "calendar_list_slots":
            return self.slots(args) if callable(self.slots) else self.slots
        if tool == "calendar_list_bookings":
            return self.bookings
        if tool == "calendar_book_call":
            return self.book
        raise AssertionError(tool)

    def tools_called(self, tool):
        return [a for t, a in self.calls if t == tool]


def market_for(client):
    return Market(client)


class BookCallTests(unittest.TestCase):

    def test_refuses_without_customer_request(self):
        client = FakeClient()
        out = C.book_call(market_for(client), "L1", "owner-x", customer_asked=False, attendees="a@b.example")
        self.assertEqual(out["status"], "refused")
        self.assertEqual(client.calls, [])

    def test_refuses_without_owner(self):
        client = FakeClient()
        for owner in (None, "", "   "):
            out = C.book_call(market_for(client), "L1", owner, customer_asked=True, attendees="a@b.example")
            self.assertEqual(out["status"], "refused")
        self.assertEqual(client.calls, [])

    def test_no_slot_means_no_booking(self):
        client = FakeClient(slots={"ok": True, "data": {"slots": []}})
        out = C.book_call(market_for(client), "L1", "owner-x", customer_asked=True, attendees="a@b.example")
        self.assertEqual(out["status"], "no_slot")
        self.assertEqual(client.tools_called("calendar_book_call"), [])

    def test_unparseable_slot_answer_means_no_booking(self):
        client = FakeClient(slots={"ok": True, "data": {"weird": 1}})
        out = C.book_call(market_for(client), "L1", "owner-x", customer_asked=True, attendees="a@b.example")
        self.assertEqual(out["status"], "no_slot")
        self.assertEqual(client.tools_called("calendar_book_call"), [])

    def test_already_booked_lead_means_no_booking(self):
        client = FakeClient(bookings={"ok": True, "data": {"bookings": [{"lead_id": "L1", "slot": "x"}]}})
        out = C.book_call(market_for(client), "L1", "owner-x", customer_asked=True, attendees="a@b.example")
        self.assertEqual(out["status"], "refused")
        self.assertEqual(client.tools_called("calendar_book_call"), [])

    def test_unreadable_bookings_refuses(self):
        client = FakeClient(bookings={"ok": True, "data": "garbage"})
        out = C.book_call(market_for(client), "L1", "owner-x", customer_asked=True, attendees="a@b.example")
        self.assertEqual(out["status"], "refused")
        self.assertEqual(client.tools_called("calendar_book_call"), [])

    def test_successful_booking_and_stable_retry_key(self):
        client = FakeClient()
        first = C.book_call(market_for(client), "L1", "owner-x", customer_asked=True, attendees="a@b.example")
        self.assertEqual(first["status"], "booked")
        self.assertEqual(first["slot"], "2027-01-05T10:00Z")
        booked = client.tools_called("calendar_book_call")
        self.assertEqual(len(booked), 1)
        self.assertEqual(booked[0]["lead_id"], "L1")
        self.assertEqual(booked[0]["slot"], "2027-01-05T10:00Z")
        self.assertEqual(booked[0]["attendees"], "a@b.example")
        # Retry: same lead and slot give the same key (the market answers the first result).
        self.assertEqual(booked[0]["idempotency_key"], C.idempotency_key("L1", "2027-01-05T10:00Z"))
        self.assertNotEqual(C.idempotency_key("L1", "a"), C.idempotency_key("L2", "a"))

    def test_unexpected_booking_answer_is_not_confirmed(self):
        for answer in ({"ok": True, "data": {"queued": True}}, {"ok": True, "data": "maybe"},
                       {"ok": True, "data": {"status": "pending"}}, {"ok": True, "data": None}):
            client = FakeClient(book=answer)
            out = C.book_call(market_for(client), "L1", "owner-x", customer_asked=True, attendees="a@b.example")
            self.assertEqual(out["status"], "not_confirmed", answer)

    def test_market_error_on_booking_is_not_confirmed(self):
        client = FakeClient(book={"ok": False, "error": "service_unavailable", "data": None})
        out = C.book_call(market_for(client), "L1", "owner-x", customer_asked=True, attendees="a@b.example")
        self.assertEqual(out["status"], "not_confirmed")

    def test_slot_outage_is_not_confirmed_and_never_booked(self):
        client = FakeClient(slots={"ok": False, "error": "service_unavailable", "data": None})
        out = C.book_call(market_for(client), "L1", "owner-x", customer_asked=True, attendees="a@b.example")
        self.assertEqual(out["status"], "not_confirmed")
        self.assertEqual(client.tools_called("calendar_book_call"), [])


if __name__ == "__main__":
    unittest.main()


class ExactLeadMatchTests(unittest.TestCase):
    def test_lead_one_does_not_block_on_a_booking_for_lead_ten(self):
        client = FakeClient(bookings={"ok": True, "data": {"bookings": [{"lead_id": "L10", "slot": "x"}]}})
        out = C.book_call(market_for(client), "L1", "owner-x", customer_asked=True, attendees="a@b.example")
        self.assertEqual(out["status"], "booked")
