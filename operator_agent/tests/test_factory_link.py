"""The Delivery agent's link to the Week 2 Software Factory (Factory contract v1). A local stub stands in for the front door,
so these tests check our side only: what we send, how we refuse, and how we read the answer. The live round trip is
experiments/factory_roundtrip.py (needs the Week 2 front door running).
    .venv/bin/python -m unittest operator_agent.tests.test_factory_link
"""
import hashlib
import hmac
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from operator_agent.factory import client as C

SECRET = "test-secret-for-the-stub"
WORLD = {"mcp_url": "https://simhours.example/api/mcp", "app_token": "app-token-test", "expires_at": "2099-01-01T00:00:00+00:00"}


class Stub(BaseHTTPRequestHandler):
    seen = []
    answer = {"accepted": True, "product_id": "p-1", "message": "new_product accepted"}

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        Stub.seen.append({"headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})  # urllib changes header capitalisation
        rpc = json.loads(body)
        out = {"jsonrpc": "2.0", "id": rpc["id"], "result": {"content": [], "structuredContent": Stub.answer}}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class FactoryLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.cfg = Path(tempfile.mkdtemp()) / "factory.yaml"
        self.cfg.write_text(f"channel: factory_v1\ncontract_version: \"1\"\nurl: {self.url}\n")
        self._cfg, self._env = C.CONFIG, os.environ.get("FACTORY_SECRET")
        C.CONFIG = self.cfg
        os.environ["FACTORY_SECRET"] = SECRET
        Stub.seen = []
        Stub.answer = {"accepted": True, "product_id": "p-1", "message": "new_product accepted"}

    def tearDown(self):
        C.CONFIG = self._cfg
        if self._env is None:
            os.environ.pop("FACTORY_SECRET", None)
        else:
            os.environ["FACTORY_SECRET"] = self._env

    # 1. no secret: nothing is sent, the order is not reported as placed
    def test_refuses_to_call_without_a_secret(self):
        os.environ.pop("FACTORY_SECRET", None)
        with self.assertRaises(RuntimeError):
            C.submit_order("o-1", "new_product", "Acme", "build it", world=WORLD)
        self.assertEqual(Stub.seen, [])

    # 2. the request carries the bearer secret, a signature over the exact body, and a JSON-RPC tools/call
    def test_request_is_authenticated_and_signed(self):
        C.submit_order("o-2", "new_product", "Acme", "build it", world=WORLD)
        seen = Stub.seen[-1]
        self.assertEqual(seen["headers"]["authorization"], f"Bearer {SECRET}")
        parts = dict(p.split("=", 1) for p in seen["headers"]["x-simhours-signature"].split(","))
        expected = hmac.new(SECRET.encode(), f"{parts['t']}.".encode() + seen["body"], hashlib.sha256).hexdigest()
        self.assertTrue(hmac.compare_digest(expected, parts["v1"]))
        self.assertLess(abs(time.time() - int(parts["t"])), 300)
        rpc = json.loads(seen["body"])
        self.assertEqual((rpc["method"], rpc["params"]["name"]), ("tools/call", "submit_order"))
        self.assertEqual(rpc["params"]["arguments"]["order_id"], "o-2")

    # 3. an accepted submission is reported as accepted; nothing more is claimed
    def test_accepted_submission_is_reported_as_accepted(self):
        out = C.submit_order("o-3", "new_product", "Acme", "build it", world=WORLD)
        self.assertIs(out["accepted"], True)

    # 3b. no real world door: refused before anything is sent (otherwise the Factory would deploy a stand-in)
    def test_refuses_without_a_real_world_door(self):
        with self.assertRaises(RuntimeError):
            C.submit_order("o-3b", "new_product", "Acme", "build it")
        self.assertEqual(Stub.seen, [])

    # 4. a state we do not know is an error, never a guess
    def test_unknown_factory_state_is_an_error(self):
        Stub.answer = {"state": "something-new"}
        with self.assertRaises(ValueError):
            C.order_status("o-4")

    # 5. an unknown order at the factory means "not there": the same number is sent again later, which is safe
    def test_unknown_order_is_reported_as_unknown(self):
        Stub.answer = {"state": "failed", "note": "unknown order"}
        self.assertEqual(C.order_status("o-5"), {"state": "unknown"})


    # 6. every state the contract names is accepted (discovering and testing were missing: a real build would have failed here)
    def test_every_contract_state_is_accepted(self):
        for state in ("queued", "discovering", "building", "testing", "deploying", "live", "failed"):
            Stub.answer = {"state": state}
            self.assertEqual(C.order_status("o-6")["state"], state)


if __name__ == "__main__":
    unittest.main()
