"""The listener survives a network failure: it backs off, reconnects and keeps serving.
    .venv/bin/python -m unittest operator_agent.tests.test_listener
"""
import unittest
from unittest import mock

from operator_agent.market_door import connector as M


class Stop(BaseException):
    """Ends the endless loop in the test (not an Exception, so serve() does not swallow it)."""


class FlakyRelay:
    """Fails with a network error on the first poll, then returns nothing, then stops the loop."""
    def __init__(self):
        self.calls, self.connects = [], 0

    def call(self, tool, args=None, timeout=60):
        self.calls.append(tool)
        if len(self.calls) == 1:
            raise OSError("[Errno -3] Temporary failure in name resolution")
        if len(self.calls) == 2:
            return {"item": None}
        raise Stop()

    def connect(self):
        self.connects += 1


class ListenerTests(unittest.TestCase):
    def test_network_failure_does_not_stop_the_listener(self):
        relay = FlakyRelay()
        logs = []
        with mock.patch.object(M.time, "sleep"):
            with self.assertRaises(Stop):
                M.serve(relay, lambda: None, log=logs.append)
        self.assertEqual(relay.calls[:2], ["endpoint_inbox_next", "endpoint_inbox_next"], "the loop must poll again after the failure")
        self.assertEqual(relay.connects, 1, "the listener must reconnect after the failure")
        self.assertTrue(any("reconnecting" in m for m in logs))


if __name__ == "__main__":
    unittest.main()
