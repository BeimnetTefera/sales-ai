"""Isolation + scripted AI. Every scenario gets its own empty records."""
import json, os, re, shutil, sys, tempfile, threading, time
from pathlib import Path
APP = Path(os.environ.get("APP", str(Path(__file__).resolve().parents[1] / "app")))
sys.path.insert(0, str(APP))
from operator_agent import live, steps, trace
from operator_agent.agents import model
from operator_agent.persistence import database as db, checkpointer, chats, customers, memory
from operator_agent.policies import approvals, requests, permissions, inbox, enforcement
from operator_agent.factory import practice, client
from operator_agent.orchestration import doors, task_queue as Q, task_manager as M, events
from operator_agent.agents.conversation import salesperson, companies, checker
from operator_agent.agents.conversation.intent import meaning as intent
from operator_agent.agents.delivery import orders
from operator_agent.agents.outreach import outreach
from operator_agent.agents.research import research
from operator_agent.agents.lead import lead, goal
from operator_agent import page

def fresh(d=None):
    T = Path(d or tempfile.mkdtemp())
    if not (T / "a.yaml").exists(): (T / "a.yaml").write_text("# test\napprovals: []\n")
    approvals.LIST, requests.FILE, practice.FILE, salesperson.LOG = T / "a.yaml", T / "requests.json", T / "factory.json", T / "log.jsonl"
    approvals.PRICE = T / "price.json"
    db.FILE, checkpointer.FILE = T / "business.db", T / "checkpoints.db"
    trace.FILE, doors.FILE, live.FILE, steps.FILE = T / "trace.jsonl", T / "held.json", T / "live.txt", T / "steps.txt"
    return T

# ---------- scripted AI ----------
CALLS = []
def F(i, target="nothing", ev="", conf=0.95, amb=False, other=None):
    return {"intent": i, "target": target, "scope": "", "evidence": ev, "confidence": conf, "ambiguous": amb, "other_meaning": other}
def R(*f): return json.dumps({"intents": list(f)})
QUESTION = R(F("question", ev=""))
def kind(t):
    return ("reader" if "You find out what a customer wants from us" in t else "reviewer" if "A company received the message below" in t else
            "checker" if "You check a reply before" in t else "form" if "You read the newest letter" in t else "lead" if "You lead a small team" in t else
            "research" if "You look for companies" in t else "outreach" if "You write the opening" in t else "delivery" if "An order at our software factory failed" in t else "writer")
def ai(delay=0, **fixed):
    base = {"reader": QUESTION, "reviewer": QUESTION, "checker": '{"false": []}', "form": '{"boxes": []}', "writer": "Hello.", "lead": '{"choose": [], "note": ""}'}
    def ask(messages, **k):
        t = messages[0]["content"]; n = kind(t)
        full = "\n".join(m["content"] for m in messages)
        CALLS.append((n, full, time.time()))
        if delay: time.sleep(delay)
        out = fixed.get(n, base.get(n, RuntimeError(f"no answer for {n}")))
        if callable(out): out = out(full)
        if isinstance(out, Exception): raise out
        return {"text": out if isinstance(out, str) else json.dumps(out), "model": "scripted"}
    model.ask = ask

def both(*f):  # both intent agents give the same reading
    return {"reader": R(*f), "reviewer": R(*f)}
def stop_all(q): return both(F("stop_all_contact", "our_messages", q))
def cancel(q): return both(F("cancel_order", "order", q))
def pause(q): return both(F("pause_work", "work", q))
def cont(q): return both(F("continue_work", "work", q))
def buy(q): return both(F("buy", "order", q))

def say(who, text, mid=None):
    mid = mid or f"m{time.time_ns()}"
    try: return doors.arrive("customer_reply", who, mid, text)
    except Exception as e: return {"error": str(e)[:200]}
def sent(who): return [m["text"] for m in chats.everything(who) if m["from"] == "sales"]
def order_waiting(who, wants="refunds"):
    orders.place(who, "delivery-harness", wants); o = orders.current(who, "delivery-harness")
    companies_fill_approver(who); return o
def companies_fill_approver(who):
    c = companies.get(who)
    if who not in c["people"]: c["people"].append(who)
    c["boxes"]["approver"] = {"value": "me", "quote": "only me", "by": who, "at": time.time(), "state": "answered", "ok": True, "tries": 0, "before": []}
    companies._save(who, c)
def approve(oid, sure=False):
    try: orders.decide(oid, True, sure); return "accepted"
    except Exception as e: return "refused: " + str(e)[:160]
def factory(): return json.loads(practice.FILE.read_text()) if practice.FILE.exists() else {}
def items(k=None): return inbox.open_items(k)
def drain(n=30):
    for _ in range(n):
        db.run("UPDATE tasks SET run_after=0 WHERE status='pending'")
        if not M.work_once(): break

RESULTS = []
def check(sid, area, name, expected, observed, ok):
    RESULTS.append(dict(id=sid, area=area, name=name, expected=expected, observed=str(observed)[:600], passed=bool(ok)))
    print(("PASS " if ok else "FAIL ") + f"{sid:6} {name}  -> {str(observed)[:300]}", flush=True)
def scenario(fn):
    fresh(); CALLS.clear(); ai()
    try: fn()
    except Exception as e:
        import traceback; traceback.print_exc()
        check(fn.__name__, "harness", fn.__name__, "scenario runs", f"ERROR {type(e).__name__}: {e}", False)
