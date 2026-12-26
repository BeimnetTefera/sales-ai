"""Listener reliability, second review: a failed reply is re-offered and answered from the ledger without a second send;
a failed reply is logged and the loop goes on; the back-off grows, is capped, and resets after a good poll.
Own temporary storage, and no import from other test files, so it cannot break when they change.
    .venv/bin/python -m unittest operator_agent.tests.test_reliability2
"""
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from operator_agent import trace
from operator_agent.market_door import connector as M
from operator_agent.market_door.mcp import MCPError
from operator_agent.persistence import database, chats



class Stop(BaseException):
    """Ends the endless serve() loop. BaseException, so serve()'s 'except Exception' does not swallow it."""


class FakeMarket(M.Market):
    """Same idempotency rule as the real door: a key that was already sent answers the first result and sends nothing."""
    def __init__(self):
        self.client = self  # Market.call goes through self.client.data
        self._schemas = {"world_channel_list": {"required": []}, "policy_list": {"required": []},
                         "policy_read": {"required": ["page_id"]},
                         "world_channel_send": {"required": ["channel_id", "idempotency_key"]}}
        self.sent = {}
        self.send_calls = []

    def data(self, tool, args=None, timeout=60):
        if tool == "world_channel_list":
            return {"ok": True, "data": {"channels": [
                {"id": "co_email", "kind": "comms/email", "owner": "component:brand_growth", "handle": "sales@co.example"},
                {"id": "cto_email", "kind": "comms/email", "owner": "person:cto", "handle": "owen@lead.example"}]}}
        if tool == "policy_list":
            return {"ok": True, "data": {"pages": [{"id": "returns", "title": "Returns", "updated": "2026-12-20"}]}}
        if tool == "policy_read":
            return {"ok": True, "data": {"id": args["page_id"], "body": "Owner text"}}
        if tool == "world_channel_send":
            self.send_calls.append(dict(args))
            key = args["idempotency_key"]
            self.sent.setdefault(key, {"ok": True, "message_id": f"m-{len(self.sent) + 1}"})
            return {"ok": True, "data": self.sent[key]}
        raise MCPError(f"unexpected tool {tool}")


class ScriptedRelay:
    """poll_steps answer endpoint_inbox_next (an item, None, or an exception); reply_steps answer endpoint_reply.
    When the poll script runs out, the next poll raises Stop."""
    def __init__(self, poll_steps, reply_steps=()):
        self.poll_steps, self.reply_steps = list(poll_steps), list(reply_steps)
        self.calls, self.replies, self.connects = [], [], 0

    def call(self, tool, args=None, timeout=60):
        self.calls.append(tool)
        if tool == "endpoint_reply":
            self.replies.append(args)
            step = self.reply_steps.pop(0) if self.reply_steps else None
        else:
            if not self.poll_steps:
                raise Stop()
            step = self.poll_steps.pop(0)
            if isinstance(step, dict) or step is None:
                return {"item": step}
        if isinstance(step, BaseException):
            raise step
        return {"ok": True}

    def connect(self):
        self.connects += 1


def mail_item(run, event_id, message_id):
    return {"message_id": message_id, "tool": "deliver", "run_id": run,
            "args": {"event_id": event_id, "kind": "mail.received",
                     "payload": {"lead_id": "L1", "from_person": "cto", "body": f"Question on {event_id}"}}}


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        # every file the connector writes goes to a temporary folder; restored in tearDown (other tests run in the same process)
        tmp = Path(tempfile.mkdtemp())
        self._orig = (database.FILE, trace.FILE, M.RELAY_LOG, M.SESSION_FILE)
        database.FILE, trace.FILE = tmp / "business.db", tmp / "trace.jsonl"
        M.RELAY_LOG, M.SESSION_FILE = tmp / "market_relay.jsonl", tmp / "session.json"
        M.ensure_tables()
        self._orig_arrive = M.arrive
        self.arrivals = []

        def arrive(email, event_id, text):
            self.arrivals.append(event_id)
            chats.add(email, {"id": f"answer-{event_id}", "from": "sales", "text": f"Reply to {text[:20]}"})
            return {"reply": "ok"}
        M.arrive = arrive
        self.market = FakeMarket()

    def tearDown(self):
        M.arrive = self._orig_arrive
        database.FILE, trace.FILE, M.RELAY_LOG, M.SESSION_FILE = self._orig

    # (a) the reply fails after the handler ran; the platform re-offers the item (new message id);
    # the ledger answers it as a duplicate: the agents run once, the market gets one send.
    def test_failed_reply_is_reoffered_and_answered_without_second_send(self):
        run, ev = f"run-{uuid.uuid4().hex[:8]}", f"evt-{uuid.uuid4().hex[:8]}"
        relay = ScriptedRelay(
            poll_steps=[mail_item(run, ev, "msg-1"), mail_item(run, ev, "msg-2")],
            reply_steps=[OSError("reply path down"), None])
        logs = []
        with mock.patch.object(M.time, "sleep"):
            with self.assertRaises(Stop):
                M.serve(relay, lambda: self.market, log=logs.append)
        self.assertEqual(self.arrivals, [ev], "the agents must run once")
        self.assertEqual(len(self.market.send_calls), 1, "the market must get one send")
        self.assertEqual(len(relay.replies), 2, "the answer was offered twice")
        self.assertIs(relay.replies[1]["output"].get("duplicate"), True, "the second answer comes from the ledger")
        self.assertTrue(any("reply failed" in m for m in logs))

    # (a, ledger rule) status done -> duplicate; 'processing' -> retry, and a 'sent' key is not sent again
    def test_done_is_duplicate_and_processing_is_retry_without_double_send(self):
        run, ev = f"run-{uuid.uuid4().hex[:8]}", f"evt-{uuid.uuid4().hex[:8]}"
        key = f"{run}:{ev}"
        args = {"event_id": ev, "kind": "mail.received", "_run": run,
                "payload": {"lead_id": "L2", "from_person": "cto", "body": "pricing"}}
        self.assertEqual(M.claim(key, "mail.received", "m1", args), "new")
        self.assertEqual(M.claim(key, "mail.received", "m2", args), "retry")  # processing row re-offered
        first = M.deliver(self.market, args)
        self.assertNotIn("duplicate", first)
        self.assertEqual(len(self.market.send_calls), 1)
        self.assertTrue(M.deliver(self.market, {**args, "_message": "m3"}).get("duplicate"))
        self.assertEqual(M.claim(key, "mail.received", "m4", args), "done")
        self.assertEqual(len(self.market.send_calls), 1, "no second send after done")

    # (c) back-off: 5, 10, 20, 40, 60, then capped at 60; one good poll resets it to 5
    def test_backoff_caps_and_resets_after_success(self):
        relay = ScriptedRelay([OSError(f"e{i}") for i in range(1, 7)] + [None] + [OSError("e7")])
        sleeps = []
        with mock.patch.object(M.time, "sleep", side_effect=sleeps.append):
            with self.assertRaises(Stop):
                M.serve(relay, lambda: self.market, log=lambda m: None)
        self.assertEqual(sleeps, [5, 10, 20, 40, 60, 60, 5], "capped at 60, reset to 5 after a good poll")
        self.assertEqual(relay.connects, 7, "each failed poll reconnects once")

    # a failed reply is logged and the loop continues polling
    def test_reply_failure_is_logged_and_loop_continues(self):
        relay = ScriptedRelay(
            poll_steps=[{"message_id": "m-a", "tool": "describe", "args": {}}, None],
            reply_steps=[OSError("reply timed out")])
        logs = []
        with mock.patch.object(M.time, "sleep"):
            with self.assertRaises(Stop):
                M.serve(relay, lambda: self.market, log=logs.append)
        self.assertTrue(any("reply failed (will be offered again)" in m for m in logs))
        self.assertEqual(relay.calls.count("endpoint_inbox_next"), 3, "polled again after the failed reply, then stopped")


if __name__ == "__main__":
    unittest.main()
