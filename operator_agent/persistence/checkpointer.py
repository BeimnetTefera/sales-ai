"""Where an unfinished run stopped. LangGraph saves here after every step, so a restart goes on from that step.
Only for resuming: when a run is finished, business.db holds everything that matters."""
import sqlite3
import threading
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

FILE = Path(__file__).resolve().parents[2] / "var" / "checkpoints.db"
_lock, _savers = threading.Lock(), {}


def saver():
    with _lock:
        if FILE not in _savers:
            FILE.parent.mkdir(parents=True, exist_ok=True)
            s = SqliteSaver(sqlite3.connect(FILE, check_same_thread=False, timeout=30))
            s.setup()
            _savers[FILE] = s
        return _savers[FILE]
