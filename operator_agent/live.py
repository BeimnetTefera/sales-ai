"""The live screen: what the customer writes, what our agents decide, what we reply, while it happens. Tests and the real page both write here.
Watch it in a second window:   tail -n 40 -f var/live.txt"""
import textwrap
import threading
import time
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "var" / "live.txt"
COLOR = {"CUSTOMER": 36, "AGENT": 32, "DECIDED": 33, "MEANING": 35, "OK": 32, "WRONG": 31, "TEST": 1, "ERROR": 31}
_lock = threading.Lock()


def show(kind, text, who=""):
    head = f"{time.strftime('%H:%M:%S')} {who.split('.')[0][:20]:<20} {kind:<8} "
    body = [w for line in str(text).splitlines() for w in (textwrap.wrap(line, 95) or [])] or ["(nothing)"]
    out = "\n".join((head if i == 0 else " " * len(head)) + b for i, b in enumerate(body))
    with _lock:
        FILE.parent.mkdir(exist_ok=True)
        with FILE.open("a") as f:
            f.write(("\n" + "─" * 110 + "\n" if kind == "TEST" else "") + f"\033[{COLOR.get(kind, 0)}m{out}\033[0m\n")
