"""Which agent gets an event. Only the door counts, never the words. Unknown door: keep it, stop, tell the owner."""
import json
import threading
import time
from pathlib import Path

import yaml

from operator_agent import steps, trace
from operator_agent.agents import cards
from operator_agent.policies import requests

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "var" / "held.json"
DOORS = yaml.safe_load((ROOT / "registry" / "doors.yaml").read_text())
_lock = threading.Lock()
for _agent in DOORS.values():
    cards.load(_agent)  # a door to an agent without a card stops the start


def agent_for(door):
    return DOORS.get(door)


def held():
    return json.loads(FILE.read_text()) if FILE.exists() else []


def hold(door, who, mid, text):
    with _lock:
        rows = held()
        if any(r["id"] == mid and r["door"] == door for r in rows):
            return
        requests._save(FILE, json.dumps([*rows, {"id": mid, "door": door, "from": who, "text": text, "at": time.time()}], indent=1))
    steps.show(who, "guard PICK", f"unknown door '{door}': kept, nothing runs, the owner page shows it")
    trace.write(who, "held", door=door, run=mid, why="no agent for this door", text=text)


def arrive(door, who, mid, text):
    """Every event comes in here. The door is set by our code, never by the sender. Save and stamp first, then pick the agent."""
    from operator_agent import live
    from operator_agent.agents.conversation import package
    from operator_agent.persistence import chats, database as db
    if not agent_for(door):
        hold(door, who, mid, text)
        return {"reply": "", "held": True}
    live.show("CUSTOMER", text, who)
    new = chats.receive(who, mid, text, door, too_long=len(text) > package.TOO_LONG)
    if len(text) > package.TOO_LONG:
        return {"reply": "", "saved": True, "held": True, "waiting_for_owner": True} if new else {"reply": "", "duplicate": True}
    if db.setting("stopped"):
        return {"reply": "", "saved": True, "stopped": True}
    try:
        return answer(who, mid)
    except Exception as err:
        live.show("ERROR", str(err)[:200], who)
        raise


def answer(who, mid=None):
    """Answer everything this customer is waiting for, now. Goes through the same task list as all other work, so two runs never answer the same person."""
    from operator_agent.orchestration import task_manager, task_queue
    from operator_agent.persistence import chats
    todo = chats.waiting(who)
    if not todo or (mid and mid not in [m["id"] for m in todo]):
        return {"reply": "", "duplicate": True}  # an earlier reply already covered this message
    done = task_manager.run_now(task_queue.add("conversation.reply", who, why="a message is waiting", by="customer"))
    return done["data"] if done else {"reply": "", "duplicate": True}


def answer_unfinished():
    """After a crash: answer the messages that were saved but never answered."""
    from operator_agent.persistence import chats
    for who in chats.unfinished():
        try:
            answer(who)
        except Exception as err:
            print(f"could not answer {who} yet: {str(err)[:200]}", flush=True)
