"""The door to the Software Factory, Factory contract v1: submit_order and order_status, same names and fields for every channel.

practice (the default) builds nothing. factory_v1 calls the Week 2 front door over HTTP, with its two proofs (secret and signature).
Which one: registry/factory.yaml. The secret comes from the environment, never from a file here.
"""
import hashlib
import hmac
import json
import os
import time
import urllib.request
import uuid
from pathlib import Path

import yaml

from operator_agent.factory import practice

CONFIG = Path(__file__).resolve().parents[2] / "registry" / "factory.yaml"
STATES = {"queued", "discovering", "building", "testing", "deploying", "live", "failed"}  # Factory contract v1 order_status states


def _config():
    return yaml.safe_load(CONFIG.read_text())


def _call(tool, args):
    cfg, secret = _config(), os.environ.get("FACTORY_SECRET")
    if not secret:
        raise RuntimeError("FACTORY_SECRET is not set, so the factory cannot be called")
    body = json.dumps({"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": "tools/call", "params": {"name": tool, "arguments": args}}).encode()
    t = str(int(time.time()))
    sign = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    req = urllib.request.Request(cfg["url"], data=body, method="POST", headers={"Content-Type": "application/json", "Accept": "application/json",
                                 "Authorization": f"Bearer {secret}", "X-SimHours-Signature": f"t={t},v1={sign}"})
    with urllib.request.urlopen(req, timeout=15) as r:
        said = json.loads(r.read())
    if said.get("error"):
        raise RuntimeError(f"the factory says: {said['error'].get('message')}")
    return said["result"]["structuredContent"]


def submit_order(order_id, kind, client_name, request_text, world=None):
    """world: the market's world door for this order (mcp_url, app_token, expires_at). Required on the real channel:
    without a real world the Factory deploys its stand-in app, so the order is refused before anything is sent."""
    if _config()["channel"] == "practice":
        return practice.submit_order(order_id=order_id, kind=kind, client_name=client_name, request_text=request_text)
    if not world or not world.get("app_token") or not str(world.get("mcp_url", "")).startswith(("https://", "http://127.0.0.1")):
        raise RuntimeError("no real world door for this order: refusing to submit (the factory would build a stand-in app)")
    return _call("submit_order", {"order_id": order_id, "kind": kind, "client_name": client_name, "request_text": request_text,
                                  "run_id": _config().get("run_id", "operator-agent"), "world": world})


def order_status(order_id):
    """{state, stage?, note?, release?}. A state we do not know is an error, never a guess."""
    said = practice.order_status(order_id) if _config()["channel"] == "practice" else _call("order_status", {"order_id": order_id})
    if said.get("state") == "failed" and said.get("note") == "unknown order":
        return {"state": "unknown"}  # the factory never got it: we send it again with the same number
    if said.get("state") not in STATES:
        raise ValueError(f"the factory gave a state we do not know: {said.get('state')!r}")
    return said
