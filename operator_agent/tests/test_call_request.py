"""Call and order requests: recorded for the owner, never booked or ordered.
    .venv/bin/python -m unittest operator_agent.tests.test_call_request
"""
import json
import tempfile
import unittest
import uuid

from operator_agent.market_door import connector as IC
from pathlib import Path

from operator_agent.tests import test_team  # noqa: F401  (points every record at a temporary folder)
from operator_agent.market_door import call_request as R
from operator_agent.persistence import chats
from operator_agent.market_door import connector as M
from operator_agent.market_door.mcp import MCPError
from operator_agent.persistence import chats, database as db


class FakeMarket:
    """Records every tool call. Slots answer as the market really does: a list of slot strings."""
    def __init__(self, slots=("p-d1-1000", "p-d3-1000"), fail=False):
        self.slots = list(slots)
        self.fail = fail
        self.calls = []

    def call(self, tool, args, timeout=60):
        self.calls.append((tool, dict(args)))
        if tool != "calendar_list_slots":
            raise AssertionError(f"unexpected market call {tool}")
        if self.fail:
            raise M.MarketError("calendar_list_slots: down")
        return list(self.slots)

    def booked_or_ordered(self):
        return [t for t, _ in self.calls if "book" in t or "order" in t or "submit" in t or "factory" in t]


ASK = "Ready to book a call and order Product A pilot for week-2."


def owner_items(email):
    return [i for i in __import__("operator_agent.policies.inbox", fromlist=["x"]).open_items("call_order_request")
            if i["customer"] == email]


class DetectTests(unittest.TestCase):
    def test_positive(self):
        self.assertEqual(R.detect_requests(ASK), {"call": True, "order": True})
        self.assertEqual(R.detect_requests("Can we schedule a call?"), {"call": True, "order": False})
        self.assertEqual(R.detect_requests("Please place an order for the pilot."), {"call": False, "order": True})

    def test_negative(self):
        self.assertEqual(R.detect_requests("Do you support air-gapped?"), {"call": False, "order": False})
        self.assertEqual(R.detect_requests("What is the order process for returns?"), {"call": False, "order": False})
        self.assertEqual(R.detect_requests(""), {"call": False, "order": False})


class RecordTests(unittest.TestCase):
    def setUp(self):
        M.ensure_tables()
        self.email = f"{uuid.uuid4().hex[:8]}@cr.market"

    def test_one_item_with_slots_and_price_and_no_booking(self):
        market = FakeMarket()
        out = R.record_request(market, self.email, "L1", ASK)
        self.assertEqual(out["slots"], ["p-d1-1000", "p-d3-1000"])
        items = owner_items(self.email)
        self.assertEqual(len(items), 1)
        text = items[0]["text"]
        for needle in ("book a call", "p-d1-1000", "p-d3-1000", f"{R.price_in_force_cents() // 100} USD", "approve the pilot order", ASK):
            self.assertIn(needle, text)
        self.assertEqual(items[0]["data"]["price_cents"], R.price_in_force_cents())
        self.assertEqual(market.booked_or_ordered(), [])

    def test_duplicate_record_does_not_duplicate_item(self):
        market = FakeMarket()
        R.record_request(market, self.email, "L2", ASK)
        R.record_request(market, self.email, "L2", ASK)
        self.assertEqual(len(owner_items(self.email)), 1)
        self.assertEqual(market.booked_or_ordered(), [])

    def test_failing_or_empty_calendar_says_no_slot_and_books_nothing(self):
        for market in (FakeMarket(fail=True), FakeMarket(slots=())):
            email = f"{uuid.uuid4().hex[:8]}@cr.market"
            out = R.record_request(market, email, "L3", ASK)
            self.assertEqual(out["slots"], [])
            text = owner_items(email)[0]["text"]
            self.assertIn("No open call slot", text)
            self.assertEqual(market.booked_or_ordered(), [])

    def test_no_request_records_nothing(self):
        market = FakeMarket()
        self.assertIsNone(R.record_request(market, self.email, "L4", "Do you support air-gapped?"))
        self.assertEqual(owner_items(self.email), [])
        self.assertEqual(market.calls, [])


class FollowUpTests(unittest.TestCase):
    def setUp(self):
        M.ensure_tables()
        self.email = f"{uuid.uuid4().hex[:8]}@fu.market"

    def test_follow_up_is_truthful_and_deduped(self):
        recorded = R.record_request(FakeMarket(), self.email, "L5", ASK)
        event = f"evt-{uuid.uuid4().hex[:8]}"
        R.follow_up(self.email, event, recorded)
        R.follow_up(self.email, event, recorded)  # a retry adds nothing
        sales = [m for m in chats.everything(self.email) if m.get("from") == "sales" and m.get("id") == f"request-{event}"]
        self.assertEqual(len(sales), 1)
        text = sales[0]["text"].lower()
        self.assertIn("p-d1-1000", text)
        self.assertIn("nothing is booked or ordered until the owner approves", text)
        for claim in ("is booked", "we booked", "order confirmed", "approved", "your order is"):
            self.assertNotIn(claim, text.replace("nothing is booked or ordered until the owner approves", ""))

    def test_no_request_no_follow_up(self):
        self.assertEqual(R.follow_up(self.email, "evt-none", None), 0)
        self.assertEqual(chats.everything(self.email), [])


class DeliverMarket(FakeMarket):
    """The calendar fake plus the few connector calls the mail path makes (channels and sends, keyed like the market)."""
    def __init__(self):
        super().__init__()
        self.sent = {}

    def email_channel(self):
        return "company_email"

    def person_address(self, person_id):
        return f"{person_id}@their.example"

    def send_text(self, channel, to, text, key):
        self.sent.setdefault(key, text)
        return {"ok": True}

    def booked_or_ordered(self):
        return [t for t, _ in self.calls if "book" in t or "order" in t or "submit" in t or "factory" in t]


class DeliverHookTests(unittest.TestCase):
    """The mail branch of deliver(): a duplicate delivery makes no second owner item and no second follow-up."""
    def setUp(self):
        M.ensure_tables()
        self.tmp = Path(tempfile.mkdtemp())
        self._orig = (M.SESSION_FILE, M.arrive)
        M.SESSION_FILE = self.tmp / "session.json"
        M.arrive = lambda email, event_id, text: {"reply": "ok"}

    def tearDown(self):
        M.SESSION_FILE, M.arrive = self._orig

    def test_duplicate_mail_event_is_exactly_once(self):
        lead, person = f"L{uuid.uuid4().hex[:6]}", "cto"
        event = f"evt-{uuid.uuid4().hex[:10]}"
        market = DeliverMarket()
        args = {"event_id": event, "kind": "mail.received",
                "payload": {"lead_id": lead, "from_person": person, "body": ASK, "subject": "Pilot"}}
        first = M.deliver(market, args)
        second = M.deliver(market, {**args, "message_id": "another"})
        self.assertTrue(second.get("duplicate"))
        email = f"{person}@{lead}.market".lower()
        self.assertEqual(len(owner_items(email)), 1)
        follow = [m for m in chats.everything(email) if m.get("id") == f"request-{event}"]
        self.assertEqual(len(follow), 1)
        self.assertEqual(market.booked_or_ordered(), [])
        self.assertEqual(first["status"], "handled")


class DecideMarket:
    """Fake market for the owner question and the calendar. ask_person answers with `reply` (or raises)."""
    def __init__(self, reply="", ask_error=None):
        self.reply = reply
        self.ask_error = ask_error
        self.calls = []

    def call(self, tool, args, timeout=60):
        self.calls.append((tool, dict(args)))
        if tool == "ask_person":
            if self.ask_error:
                raise self.ask_error
            return {"reply": self.reply}
        if tool == "calendar_list_slots":
            return ["d18-1000", "d21-1400"]
        if tool == "calendar_list_bookings":
            return []
        if tool == "calendar_book_call":
            return {"status": "ok", "booked": True}
        raise AssertionError(f"unexpected market call {tool}")

    def tools(self):
        return [t for t, _ in self.calls]

    def booked_args(self):
        return [a for t, a in self.calls if t == "calendar_book_call"]


class ApprovalMarket(DecideMarket):
    """Calendar answers as DecideMarket, plus the team-chat approval tools."""
    def __init__(self, decision="pending", request_error=None):
        super().__init__()
        self.decision, self.request_error = decision, request_error

    def call(self, tool, args, timeout=60):
        if tool == "teamchat_request_approval":
            self.calls.append((tool, dict(args)))
            if self.request_error:
                raise self.request_error
            return {"ok": True, "data": {"status": "ok", "response": {"approval_id": f"ap-{args['subject']}-{uuid.uuid4().hex[:6]}"}}}
        if tool == "teamchat_get_approval":
            self.calls.append((tool, dict(args)))
            return {"ok": True, "data": {"status": "ok", "response": {"status": self.decision}}}
        return super().call(tool, args, timeout)


SLOTS = ["d18-1000", "d21-1400"]
ATTENDEES = "cto@lead.example"


class DecideCallTests(unittest.TestCase):
    def setUp(self):
        M.ensure_tables()
        self.email = f"{uuid.uuid4().hex[:8]}@dc.market"

    def decide(self, market, slots=SLOTS):
        return R.decide_call(market, "s-test", self.email, f"L{uuid.uuid4().hex[:6]}", slots, ATTENDEES)

    def flow(self, decision="pending", request_error=None):
        market = ApprovalMarket(decision=decision, request_error=request_error)
        session = f"s-{uuid.uuid4().hex[:8]}"
        out = R.decide_call(market, session, self.email, f"L{uuid.uuid4().hex[:6]}", SLOTS, ATTENDEES)
        return market, session, out

    def test_request_goes_to_the_owner_channel_with_the_exact_lead_and_books_nothing(self):
        market, _session, out = self.flow()
        self.assertEqual(out["status"], "pending_owner")
        req = [a for t, a in market.calls if t == "teamchat_request_approval"]
        self.assertEqual(len(req), 1)
        self.assertEqual(req[0]["channel"], "owner_slack")
        self.assertNotIn(":", req[0]["subject"])
        self.assertEqual(req[0]["amount"], 0)
        self.assertNotIn("calendar_book_call", market.tools())

    def test_failed_request_is_kept_and_retried_on_the_handle_then_sent(self):
        class FailsOnce(ApprovalMarket):
            def call(self, tool, args, timeout=60):
                if tool == "teamchat_request_approval" and args["channel"] == "owner_slack":
                    self.calls.append((tool, dict(args)))
                    raise RuntimeError("channel not found")
                return super().call(tool, args, timeout)
        market = FailsOnce()
        session = f"s-{uuid.uuid4().hex[:8]}"
        out = R.decide_call(market, session, self.email, f"L{uuid.uuid4().hex[:6]}", SLOTS, ATTENDEES)
        self.assertEqual(out["status"], "pending_owner")
        self.assertIn("channel not found", out["error"])
        self.assertEqual(len(R.approvals.unsent(session)), 1)
        self.assertEqual(R.approvals.waiting(session), [])  # a failed request is not a pending one
        IC.resume_approvals(market, session)  # the next tick sends it again, on the handle
        channels = [a["channel"] for t, a in market.calls if t == "teamchat_request_approval"]
        self.assertEqual(channels, ["owner_slack", "owner-approvals"])
        self.assertEqual(R.approvals.unsent(session), [])
        self.assertEqual(len(R.approvals.waiting(session)), 1)
        self.assertNotIn("calendar_book_call", market.tools())

    def test_missing_approval_id_is_an_error_with_the_answer_kept(self):
        class NoId(ApprovalMarket):
            def call(self, tool, args, timeout=60):
                if tool == "teamchat_request_approval":
                    self.calls.append((tool, dict(args)))
                    return {"ok": True, "data": {"status": "ok", "response": {"state": "queued"}}}
                return super().call(tool, args, timeout)
        status, why = R.approvals.request(NoId(), "owner_slack", "c6", 0, "x", "s")
        self.assertEqual(status, R.approvals.ERROR)
        self.assertIn("no approval_id", why)
        self.assertIn("queued", why)

    def test_approved_on_read_back_books_the_first_slot_once(self):
        market, session, _out = self.flow(decision="approved")
        results = IC.resume_approvals(market, session)
        self.assertEqual(len(results), 1)
        self.assertEqual(len(market.booked_args()), 1)
        self.assertEqual(market.booked_args()[0]["slot"], "d18-1000")
        IC.resume_approvals(market, session)  # a second read does not book again
        self.assertEqual(len(market.booked_args()), 1)

    def test_pending_on_read_back_books_nothing_and_keeps_waiting(self):
        market, session, _out = self.flow(decision="pending")
        self.assertEqual(IC.resume_approvals(market, session), [])
        self.assertNotIn("calendar_book_call", market.tools())
        self.assertEqual(len(R.approvals.waiting(session)), 1)

    def test_rejected_books_nothing_and_says_so(self):
        market, session, _out = self.flow(decision="rejected")
        results = IC.resume_approvals(market, session)
        self.assertEqual(results[0]["status"], "declined_by_owner")
        self.assertNotIn("calendar_book_call", market.tools())

    def test_request_failure_books_nothing(self):
        market, _session, out = self.flow(request_error=RuntimeError("service_unavailable"))
        self.assertEqual(out["status"], "pending_owner")
        self.assertNotIn("calendar_book_call", market.tools())

    def test_empty_slots_is_no_slot_without_asking(self):
        market = ApprovalMarket()
        out = R.decide_call(market, f"s-{uuid.uuid4().hex[:8]}", self.email, "L1", [], ATTENDEES)
        self.assertEqual(out, {"status": "no_slot"})
        self.assertNotIn("teamchat_request_approval", market.tools())

    def test_follow_up_for_pending_claims_no_booking(self):
        text = R.follow_up_for("pending_owner", SLOTS)
        self.assertNotIn("Your discovery call is booked", text)
        self.assertNotIn("booked for", text)
        self.assertIn("Nothing is booked yet", text)

    def test_follow_up_for_each_status(self):
        self.assertEqual(R.follow_up_for("booked", "d18-1000"), "Your discovery call is booked for d18-1000.")
        self.assertEqual(R.follow_up_for("declined_by_owner", SLOTS), "The owner has declined to book a call for now.")
        self.assertEqual(R.follow_up_for("no_slot", []),
                         "The owner has no open call slot right now. Nothing is booked.")


if __name__ == "__main__":
    unittest.main()


class OrderApprovalTests(unittest.TestCase):
    """A pilot order needs the owner's approval at the price in force. Approval never submits an order itself."""
    def setUp(self):
        M.ensure_tables()
        self.email = f"{uuid.uuid4().hex[:8]}@ord.market"

    def test_order_request_is_money_at_the_price_in_force_and_orders_nothing(self):
        market = ApprovalMarket()
        session = f"s-{uuid.uuid4().hex[:8]}"
        R.decide_order(market, session, self.email, "L7", "Elena will submit the Product A pilot order at $4,000.")
        req = [a for t, a in market.calls if t == "teamchat_request_approval"]
        self.assertEqual(len(req), 1)
        self.assertEqual(req[0]["amount"], R.price_in_force_cents())  # the price in force, from the card
        self.assertEqual(req[0]["subject"], "L7")
        self.assertIn(f"{R.price_in_force_cents() // 100} USD", req[0]["reason"])  # the price in force, from the card
        self.assertNotIn("$4,000 USD", req[0]["reason"])  # the customer's price is not the price we ask for

    def test_approved_tells_the_customer_and_submits_no_order(self):
        market = ApprovalMarket(decision="approved")
        session = f"s-{uuid.uuid4().hex[:8]}"
        R.decide_order(market, session, self.email, "L8", "order the pilot")
        IC.resume_approvals(market, session)
        self.assertFalse([t for t in market.tools() if "submit" in t or "order" in t and t != "teamchat_request_approval"])
        texts = [m["text"] for m in chats.everything(self.email) if str(m.get("id", "")).startswith("order-")]
        self.assertEqual(len(texts), 1)
        self.assertIn("approved", texts[0])

    def test_rejected_or_pending_orders_nothing(self):
        for decision in ("rejected", "pending"):
            market = ApprovalMarket(decision=decision)
            session = f"s-{uuid.uuid4().hex[:8]}"
            email = f"{uuid.uuid4().hex[:8]}@ord.market"
            R.decide_order(market, session, email, "L9", "order the pilot")
            IC.resume_approvals(market, session)
            self.assertFalse([t for t in market.tools() if "submit" in t])
            texts = [m["text"] for m in chats.everything(email) if str(m.get("id", "")).startswith("order-")]
            if decision == "rejected":
                self.assertEqual(len(texts), 1)
                self.assertIn("not approved", texts[0])
            else:
                self.assertEqual(texts, [])
