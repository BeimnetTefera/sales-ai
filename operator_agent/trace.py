"""One line for every step: what started it, which agent, what it saw, which model, what it did and why. Never changed afterwards.
Later we learn from these lines ("dreaming"), so failures are written too. They go to traces/trace.jsonl."""
import json
import threading
import time
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "traces" / "trace.jsonl"
_lock, _now = threading.Lock(), {}


def start(customer, door, ids):
    _now[customer.strip().lower()] = {"run": "+".join(ids), "door": door}


def write(customer, step, **more):
    who = customer.strip().lower()
    line = {"at": time.time(), **_now.get(who, {}), "customer": who, "step": step, **{k: v for k, v in more.items() if v is not None}}
    with _lock:
        FILE.parent.mkdir(exist_ok=True)
        with FILE.open("a") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
