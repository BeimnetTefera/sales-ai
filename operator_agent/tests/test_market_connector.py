"""Tests for the Sim Hours market connector. The market is replaced by a fake that copies the real idempotency rule:
the same idempotency_key answers the first result and sends nothing again. The AI is replaced by a fixed reply.
    .venv/bin/python -m unittest operator_agent.tests.test_market_connector
"""
import json
import tempfile
import unittest
import uuid
from pathlib import Path

from operator_agent.tests import test_team  # noqa: F401  (points every record at a temporary folder)
from operator_agent.market_door import connector as M
from operator_agent.market_door.mcp import MCPError
from operator_agent.persistence import chats, database as db


class FakeClient:
    """Stands in for the world door. Schemas are the ones the market really listed (var/market_probe.jsonl)."""
    SCHEMAS = {
        "world_channel_send": {"required": ["channel_id", "idempotency_key"]},
        "world_channel_list": {"required": []},
        "policy_list": {"required": []},
        "policy_read": {"required": ["page_id"]},
        "crm_record_opt_out": {"required": ["person_id", "reason", "idempotency_key"]},
        "crm_apply_owner_policy": {"required": ["min_price_cents", "min_free_company_size", "idempotency_key"]},
    }

    def __init__(self):
        self.sent = {}          # idempotency_key -> first answer (the market's own rule)
        self.send_calls = []    # every call we made, duplicates included
        self.fail_next = 0      # how many sends to refuse before working again
        self.updated = "2026-12-20"
        self.crm_calls = []     # opt-outs and owner policy writes, by tool name
        self.crm_done = {}      # idempotency_key -> first answer

    def tools(self):
        return [{"name": k, "inputSchema": v} for k, v in self.SCHEMAS.items()]

    CHANNELS = [  # shaped like the market's real world_channel_list (fields: id, kind, owner, handle)
        {"id": "practice_email", "kind": "comms/email", "owner": "component:brand_growth", "handle": "sandbox@verifieddelivery.example"},
        {"id": "cto_email", "kind": "comms/email", "owner": "person:cto", "handle": "owen@solisanalytics.example"},
        {"id": "owner_slack", "kind": "comms/slack", "owner": "person:p_owner", "handle": "#practice-approvals"},
    ]

    def data(self, tool, args=None, timeout=60):
        """Answers in the market's envelope {ok, data, error, grade}, as the real door does."""
        args = args or {}
        if tool == "world_channel_list":
            return {"ok": True, "data": {"channels": self.CHANNELS, "count": len(self.CHANNELS)}, "error": None, "grade": None}
        if tool == "policy_list":
            return {"ok": True, "data": {"pages": [{"id": "returns", "title": "Returns", "updated": self.updated}]}, "error": None, "grade": None}
        if tool == "policy_read":
            return {"ok": True, "data": {"id": args["page_id"], "body": f"Owner text for {args['page_id']}"}, "error": None, "grade": None}
        if tool in ("crm_record_opt_out", "crm_apply_owner_policy"):
            self.crm_calls.append((tool, dict(args)))
            key = args["idempotency_key"]
            if key not in self.crm_done:
                self.crm_done[key] = {"recorded": True, "tool": tool}
            return {"ok": True, "data": self.crm_done[key], "error": None, "grade": None}
        if tool == "world_channel_send":
            self.send_calls.append(dict(args))
            if self.fail_next:
                self.fail_next -= 1
                raise MCPError("world_channel_send: the market is down")
            key = args["idempotency_key"]
            if key not in self.sent:
                self.sent[key] = {"ok": True, "message_id": f"m-{len(self.sent) + 1}", "to": args["to"], "text": args["payload"]["text"]}
            return {"ok": True, "data": self.sent[key], "error": None, "grade": None}
        raise MCPError(f"unexpected tool {tool}")


def fresh_ids():
    return f"evt-{uuid.uuid4().hex[:10]}", f"msg-{uuid.uuid4().hex[:10]}"


def mail(event_id, lead, person, body=None):
    body = body or f"Pilot question from {lead}"  # unique per lead: tests find their own sends by this text
    return {"event_id": event_id, "kind": "mail.received",
            "payload": {"lead_id": lead, "from_person": person, "body": body, "subject": "Pilot", "lead_id": lead}}


class Replies:
    """Replaces the AI front door: saves one fixed reply to the chat, as the Conversation agent would."""
    def __init__(self):
        self.calls = []

    def __call__(self, email, event_id, text):
        self.calls.append((email, event_id))
        chats.add(email, {"id": f"answer-{event_id}", "from": "sales", "text": f"Reply to: {text[:30]}"})
        return {"reply": "ok"}


class ConnectorTests(unittest.TestCase):
    def setUp(self):
        M.ensure_tables()
        self.tmp = Path(tempfile.mkdtemp())
        self._orig = (M.SESSION_FILE, M.arrive)
        M.SESSION_FILE = self.tmp / "session.json"
        self.replies = Replies()
        M.arrive = self.replies
        self.client = FakeClient()
        self.market = M.Market(self.client)

    def tearDown(self):
        M.SESSION_FILE, M.arrive = self._orig
        db.setting("market_session", "")  # a session set by one test must not reach another

    # 1. a duplicate event: one reply, one send, the second delivery changes nothing
    def test_duplicate_event_is_processed_once(self):
        ev, _ = fresh_ids()
        lead, person = f"L{uuid.uuid4().hex[:6]}", "cto"
        first = M.deliver(self.market, mail(ev, lead, person))
        second = M.deliver(self.market, {**mail(ev, lead, person), "message_id": "a-new-message-id"})
        self.assertEqual(first["status"], "handled")
        self.assertTrue(second.get("duplicate"))
        self.assertEqual(len(self.replies.calls), 1, "the agents ran twice")
        self.assertEqual(len(self.client.send_calls), 1, "the market got two sends")
        self.assertEqual(db.row("SELECT status FROM market_events WHERE event_id=?", f"local:{ev}")["status"], "done")

    # 2. the market refuses the send: the event is NOT done, nothing is reported as sent
    def test_failed_send_is_not_marked_done(self):
        ev, _ = fresh_ids()
        lead = f"L{uuid.uuid4().hex[:6]}"
        self.client.fail_next = 1
        with self.assertRaises(M.MarketError):
            M.deliver(self.market, mail(ev, lead, "cto"))
        row = db.row("SELECT status, error FROM market_events WHERE event_id=?", f"local:{ev}")
        self.assertEqual(row["status"], "processing")
        self.assertIn("market is down", row["error"])
        self.assertIsNone(db.row("SELECT 1 AS x FROM market_sends WHERE status='sent' AND email LIKE ?", f"%@{lead}.market"))

    # 3. retry after a failed send: same key, sent once, then done
    def test_resume_after_failure_sends_once(self):
        ev, _ = fresh_ids()
        lead = f"L{uuid.uuid4().hex[:6]}"
        self.client.fail_next = 1
        with self.assertRaises(M.MarketError):
            M.deliver(self.market, mail(ev, lead, "cto"))
        results = M.resume(self.market)
        self.assertIn((f"local:{ev}", "done"), results)
        self.assertEqual(db.row("SELECT status FROM market_events WHERE event_id=?", f"local:{ev}")["status"], "done")
        # resume() also finishes events left by earlier tests, so count only this test's lead
        keys = {c["idempotency_key"] for c in self.client.send_calls if lead in c["payload"]["text"]}
        self.assertEqual(len(keys), 1, "the retry used a different key")
        self.assertEqual(len([v for v in self.client.sent.values() if lead in v["text"]]), 1)

    # 4. crash after the market accepted the send but before we recorded it: the retry reuses the key, the market does not send again
    def test_crash_after_market_accepted_does_not_resend(self):
        ev, _ = fresh_ids()
        lead = f"L{uuid.uuid4().hex[:6]}"
        M.deliver(self.market, mail(ev, lead, "cto"))  # sent once, all recorded
        email = f"cto@{lead}.market"
        db.run("UPDATE market_sends SET status='pending' WHERE email=?", email)  # pretend the record was lost in the crash
        db.run("UPDATE market_events SET status='processing' WHERE event_id=?", f"local:{ev}")
        M.resume(self.market)
        self.assertEqual(len(self.client.sent), 1, "the market received a second, different message")
        self.assertEqual(db.row("SELECT status FROM market_sends WHERE email=?", email)["status"], "sent")

    # 5. an event kind with no agent is held for the owner, never answered as handled by an agent
    def test_unknown_kind_is_held(self):
        ev, _ = fresh_ids()
        out = M.deliver(self.market, {"event_id": ev, "kind": "order.shipped", "payload": {}})
        self.assertEqual(out["status"], "deferred")
        self.assertEqual(self.replies.calls, [])
        self.assertEqual(db.row("SELECT status FROM market_events WHERE event_id=?", f"local:{ev}")["status"], "held")

    # 6. the world door: the operator's token is picked, a door without a token is refused
    def test_door_needs_url_and_token(self):
        url, token = M.door_from({"mcp_url": "https://x/api/mcp", "app_token": "t1", "factory_token": "t2"})
        self.assertEqual((url, token), ("https://x/api/mcp", "t1"))
        with self.assertRaises(M.MarketError):
            M.door_from({"mcp_url": "https://x/api/mcp"})

    def test_start_session_saves_the_door_and_stop_sets_kill_switch(self):
        out = M.handle({"tool": "start_session", "args": {"run_id": "r1", "world": {"mcp_url": "https://x/api/mcp", "app_token": "t1", "expires_at": "later"}}},
                       lambda: self.market)
        self.assertEqual(out, {"session_id": "r1", "accepted": True})
        self.assertEqual(json.loads(M.SESSION_FILE.read_text())["token"], "t1")
        M.handle({"tool": "stop", "args": {"reason": "check"}}, lambda: self.market)
        self.assertEqual(M.handle({"tool": "status", "args": {}}, lambda: self.market)["state"], "stopped")
        db.setting("stopped", "")  # leave the shared test database as we found it

    # 7. the Market wrapper refuses a call with a missing required argument before the market sees it
    def test_missing_argument_is_refused_locally(self):
        with self.assertRaises(M.MarketError):
            self.market.call("world_channel_send", {"channel_id": "email-main"})
        self.assertEqual(self.client.send_calls, [])

    # 8. a market answer that says ok: false is an error, not a success
    def test_market_error_answer_is_not_success(self):
        self.client.data_orig = self.client.data
        self.client.data = lambda tool, args=None, timeout=60: {"ok": False, "error": "channel_unknown"} if tool == "world_channel_send" else self.client.data_orig(tool, args)
        with self.assertRaises(M.MarketError):
            self.market.send_text("email-main", "cto", "hi", f"k-{uuid.uuid4().hex}")

    # 9. policy changes are noticed on the next refresh, and the Lead is told once
    def test_policy_change_is_detected(self):
        page = f"returns-{uuid.uuid4().hex[:6]}"
        self.client.SCHEMAS  # shape check only
        orig = self.client.data
        self.client.data = lambda tool, args=None, timeout=60: ({"pages": [{"id": page, "title": "Returns", "updated": self.client.updated}]}
                                                               if tool == "policy_list" else orig(tool, args))
        first = M.refresh_policy(self.market)
        again = M.refresh_policy(self.market)
        self.client.updated = "2026-12-26"
        changed = M.refresh_policy(self.market)
        self.assertIn(page, first)
        self.assertEqual(again, [])
        self.assertEqual(changed, [page])

    # 10. the conversation agent's reply has no id (found by the first practice run): it must still be sent, once
    def test_reply_without_id_is_sent_once(self):
        ev, _ = fresh_ids()
        lead = f"L{uuid.uuid4().hex[:6]}"
        email = f"cto@{lead}.market"
        M.arrive = lambda e, eid, text: chats.add(e, {"from": "sales", "text": f"The price for {lead} is 500 USD."}) and {"reply": "ok"}
        M.deliver(self.market, mail(ev, lead, "cto"))
        M.send_replies(self.market, email)  # a second pass must not send again
        mine = [c for c in self.client.send_calls if lead in c["payload"]["text"]]
        self.assertEqual(len(mine), 1, "a confirmed reply must not be sent again by a second pass")
        self.assertEqual(len([v for v in self.client.sent.values() if lead in v["text"]]), 1)
        self.assertEqual(db.row("SELECT status FROM market_events WHERE event_id=?", f"local:{ev}")["status"], "done")


    # 11. the company sends from its own email channel, and to the customer's own address from the market's channel list
    def test_channel_and_address_come_from_the_market(self):
        self.assertEqual(self.market.email_channel(), "practice_email")
        self.assertEqual(self.market.person_address("cto"), "owen@solisanalytics.example")
        with self.assertRaises(M.MarketError):
            self.market.person_address("nobody")


    # 12. "never write again" is recorded in the market's CRM, once; an ordinary customer is not opted out
    def test_optout_is_recorded_once_and_only_when_stopped(self):
        from operator_agent.persistence import customers
        lead = f"l{uuid.uuid4().hex[:6]}"
        email = f"opt{uuid.uuid4().hex[:4]}@{lead}.market"
        customers.ensure(email)
        self.assertIsNone(M.record_optout(self.market, email, "opt"))  # not stopped yet
        db.run("UPDATE permissions SET contact='stopped' WHERE customer_id=(SELECT id FROM customers WHERE email=?)", email)
        M.record_optout(self.market, email, "opt")
        M.record_optout(self.market, email, "opt")  # a second message must not record it again
        calls = [c for c in self.client.crm_calls if c[0] == "crm_record_opt_out" and c[1]["person_id"] == "opt"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(db.row("SELECT status FROM market_actions WHERE key='optout:local:opt'")["status"], "done")

    # 13. an owner price change with no minimum company size yet: our card gets the new price, the market's CRM write waits, the owner is asked
    def test_owner_change_waits_for_the_owner_number(self):
        ev, _ = fresh_ids()
        card = self.tmp / "card.yaml"
        card.write_text("price:\n  amount: 500\n  currency: USD\n")
        args = {"event_id": ev, "kind": "owner.changed", "payload": {"new_pilot_price_cents": 450000, "product_id": "product-a"}}
        orig_card, orig_owner = M.CARD, M.OWNER_POLICY
        M.CARD = card
        M.OWNER_POLICY = self.tmp / "policy.yaml"  # no numbers in it: the owner has not given the minimum
        M.OWNER_POLICY.write_text("numbers:\n  workers: 4\n")
        try:
            M.deliver(self.market, args)
        finally:
            M.CARD, M.OWNER_POLICY = orig_card, orig_owner
        self.assertIn("amount: 4500", card.read_text())
        self.assertEqual(db.row("SELECT status FROM market_events WHERE event_id=?", f"local:{ev}")["status"], "held")
        self.assertEqual(self.client.crm_calls, [])

    # 14. with the number known: the card and the market's CRM both get the new price
    def test_owner_change_applies_to_card_and_crm(self):
        ev, _ = fresh_ids()
        card = self.tmp / "card.yaml"
        card.write_text("price:\n  amount: 500\n  currency: USD\n")
        args = {"event_id": ev, "kind": "owner.changed", "payload": {"new_pilot_price_cents": 450000, "product_id": "product-a"}}
        M.apply_owner_change(self.market, args, min_free=5, card=card)
        self.assertIn("amount: 4500", card.read_text())
        self.assertEqual(self.client.crm_calls, [("crm_apply_owner_policy", {"min_price_cents": 450000, "min_free_company_size": 5,
                                                                             "idempotency_key": f"owner-local-{ev}"})])
        M.apply_owner_change(self.market, args, min_free=5, card=card)  # a retry does not call the market again
        self.assertEqual(len(self.client.crm_calls), 1)

    # 15. the owner's pages are read and their words saved, so the agents can use them
    def test_policy_words_are_saved(self):
        page = f"brief-{uuid.uuid4().hex[:6]}"
        orig = self.client.data
        self.client.data = lambda tool, args=None, timeout=60: (
            {"ok": True, "data": {"pages": [{"id": page, "title": "Brief", "updated": "2026-12-20"}]}, "error": None, "grade": None} if tool == "policy_list"
            else {"ok": True, "data": {"id": page, "body": "Minimum company size: 5 people."}, "error": None, "grade": None} if tool == "policy_read"
            else orig(tool, args))
        M.refresh_policy(self.market)
        self.assertEqual(db.row("SELECT body FROM market_policy_text WHERE page_id=?", page)["body"], "Minimum company size: 5 people.")


    # 16. REGRESSION (run 01a2afeb): the scenario reuses event ids between runs. An event from a NEW run must be processed,
    #     even though an earlier run already has the same event_id. The bug answered "duplicate" and dropped the customer.
    def test_new_run_with_a_reused_event_id_is_processed(self):
        ev = f"p1-mail-{uuid.uuid4().hex[:6]}"  # same id in both runs, as the practice scenario does
        lead = f"L{uuid.uuid4().hex[:6]}"
        first = M.deliver(self.market, {**mail(ev, lead, "cto"), "_run": "aaaa1111-0000-x", "_message": "msg-1"})
        second = M.deliver(self.market, {**mail(ev, lead, "cto"), "_run": "bbbb2222-0000-y", "_message": "msg-2"})
        self.assertNotIn("duplicate", first)
        self.assertNotIn("duplicate", second, "a new run's customer was treated as a duplicate of the old run")
        self.assertEqual(len(self.replies.calls), 2)
        self.assertEqual(len(self.client.sent), 2, "each run's customer must get its own reply")

    # 17. the same event delivered again within one run: answered as a duplicate, replied to once
    def test_same_run_duplicate_is_answered_and_replied_once(self):
        ev = f"p1-mail-{uuid.uuid4().hex[:6]}"
        lead = f"L{uuid.uuid4().hex[:6]}"
        args = {**mail(ev, lead, "cto"), "_run": "cccc3333-0000-z"}
        M.deliver(self.market, {**args, "_message": "msg-a"})
        again = M.deliver(self.market, {**args, "_message": "msg-b"})
        self.assertEqual(again["status"], "handled")
        self.assertTrue(again.get("duplicate"))
        self.assertEqual(len([c for c in self.replies.calls if c[1] == ev]), 1)
        self.assertEqual(len([v for v in self.client.sent.values() if lead in v["text"]]), 1)

    # 18. the market's message id is kept with the ledger row, so a later check can match it to the market's record
    def test_message_id_is_kept_in_the_ledger(self):
        ev = f"p1-mail-{uuid.uuid4().hex[:6]}"
        lead = f"L{uuid.uuid4().hex[:6]}"
        M.deliver(self.market, {**mail(ev, lead, "cto"), "_run": "dddd4444-0000-w", "_message": "msg_keepme_1"})
        row = db.row("SELECT message_id FROM market_events WHERE event_id=?", f"dddd4444-0000-w:{ev}")
        self.assertEqual(row["message_id"], "msg_keepme_1")


    # 19. REGRESSION (practice run 01a2b048): a stop from an earlier run must not silence the next session
    def test_new_session_clears_a_stale_stop(self):
        db.setting("stopped", "1")
        M.handle({"tool": "start_session", "args": {"run_id": "r-new", "world": {"mcp_url": "https://x/api/mcp", "app_token": "t9"}}},
                 lambda: self.market)
        self.assertFalse(db.setting("stopped"))

    # 20. REGRESSION: a customer saved while stopped is not answered, so the event must NOT be marked done
    def test_stopped_delivery_is_not_marked_done(self):
        ev, _ = fresh_ids()
        lead = f"L{uuid.uuid4().hex[:6]}"
        M.arrive = lambda e, eid, text: {"reply": "", "saved": True, "stopped": True}
        with self.assertRaises(M.MarketError):
            M.deliver(self.market, {**mail(ev, lead, "cto"), "_run": "stop-test-1111"})
        row = db.row("SELECT status FROM market_events WHERE event_id=?", "stop-test-1111:" + ev)
        self.assertEqual(row["status"], "processing")


if __name__ == "__main__":
    unittest.main()
