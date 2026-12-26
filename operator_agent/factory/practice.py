"""A stand-in for the Week 2 factory: takes orders with the same field names, builds nothing.
Like the real one, the same order_id twice is one order. It counts every copy it gets, so tests can see repeats.
It never pretends to build: an order stays "queued" until a person writes another state into var/factory.json, for example
"state": "failed", "note": "3 rounds of hidden checks failed". The owner page has buttons for that."""
import json
import threading
from pathlib import Path

FILE = Path(__file__).resolve().parents[2] / "var" / "factory.json"
_lock = threading.Lock()


def submit_order(order_id, kind, client_name, request_text):
    with _lock:
        got = json.loads(FILE.read_text()) if FILE.exists() else {}
        if order_id in got:
            got[order_id]["copies"] += 1
        else:
            got[order_id] = {"kind": kind, "client_name": client_name, "request_text": request_text, "copies": 1}
        FILE.parent.mkdir(exist_ok=True)
        FILE.write_text(json.dumps(got, indent=1))
    return {"accepted": True}


def order_status(order_id):
    got = json.loads(FILE.read_text()) if FILE.exists() else {}
    o = got.get(order_id)
    if not o:
        return {"state": "failed", "note": "unknown order"}
    return {k: v for k, v in {"state": o.get("state", "queued"), "stage": o.get("stage"), "note": o.get("note"), "release": o.get("release")}.items() if v}


def pretend(order_id, state, note=""):
    """Only for practice: say what the factory would report."""
    with _lock:
        got = json.loads(FILE.read_text())
        got[order_id].update(state=state, note=note)
        FILE.write_text(json.dumps(got, indent=1))
