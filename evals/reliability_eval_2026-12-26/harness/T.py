"""New harness (second evaluation). Isolated records per scenario, scripted AI by role, and a FACTORY SPY:
every submit is recorded at the channel itself, so a check never relies on the state the application reports."""
import json, os, re, sys, tempfile, threading, time, traceback
from pathlib import Path
APP = Path(os.environ["APP"]); sys.path.insert(0, str(APP))
from operator_agent import live, steps, trace, page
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
REAL_ASK, REAL_SUBMIT, REAL_STATUS = model.ask, practice.submit_order, practice.order_status

def fresh(d=None):
    T = Path(d or tempfile.mkdtemp(prefix="ev_"))
    if not (T / "a.yaml").exists(): (T / "a.yaml").write_text("# test\napprovals: []\n")
    approvals.LIST, requests.FILE, practice.FILE, salesperson.LOG = T / "a.yaml", T / "requests.json", T / "factory.json", T / "log.jsonl"
    approvals.PRICE = T / "price.json"
    db.FILE, checkpointer.FILE = T / "business.db", T / "checkpoints.db"
    trace.FILE, doors.FILE, live.FILE, steps.FILE = T / "trace.jsonl", T / "held.json", T / "live.txt", T / "steps.txt"
    return T

# ---- factory spy: down / up / lost answer
SPY, MODE = [], {"v": "up"}
def _submit(order_id, kind, client_name, request_text):
    if MODE["v"] == "down": raise RuntimeError("factory unreachable")
    SPY.append({"order_id": order_id, "client": client_name, "text": request_text, "t": time.time()})
    if callable(MODE.get("hook")): MODE["hook"]()
    r = REAL_SUBMIT(order_id=order_id, kind=kind, client_name=client_name, request_text=request_text)
    if MODE["v"] == "lost": raise TimeoutError("answer lost after the factory took it")
    return r
def _status(order_id):
    if MODE["v"] == "down": raise RuntimeError("factory unreachable")
    return REAL_STATUS(order_id)
practice.submit_order, practice.order_status = _submit, _status
def factory(): return json.loads(practice.FILE.read_text()) if practice.FILE.exists() else {}

# ---- scripted AI
CALLS = []
def F(i, target="nothing", ev="", conf=0.95, amb=False, other=None):
    return {"intent": i, "target": target, "scope": "", "evidence": ev, "confidence": conf, "ambiguous": amb, "other_meaning": other}
def R(*f): return json.dumps({"intents": list(f)})
QUESTION = R(F("question"))
KIND = [("reader", "You find out what a customer wants from us"), ("reviewer", "A company received the message below"), ("checker", "You check a reply before"), ("form", "You read the newest letter"),
        ("lead", "You lead a small team"), ("research", "You look for companies"), ("outreach", "You write the opening"), ("delivery", "An order at our software factory failed")]
def kind(t): return next((k for k, w in KIND if w in t), "writer")
BASE = {"reader": QUESTION, "reviewer": QUESTION, "checker": '{"false": []}', "form": '{"boxes": []}', "writer": "Hello there.", "lead": '{"choose": [], "note": ""}',
        "outreach": '{"opening": "You answer requests by hand.", "claims": [1]}', "delivery": '{"plain": "Checks failed.", "advice": "build_again"}'}
def ai(delay=0, **fixed):
    def ask(messages, **k):
        full = "\n".join(m["content"] for m in messages); n = kind(messages[0]["content"])
        if n == "writer" and "facts" in full[:0]: pass
        CALLS.append((n, full, time.time()))
        if delay: time.sleep(delay)
        out = fixed.get(n, BASE.get(n))
        if out is None: raise RuntimeError(f"no scripted answer for {n}")
        if callable(out): out = out(full)
        if isinstance(out, BaseException): raise out
        return {"text": out if isinstance(out, str) else json.dumps(out), "model": "scripted"}
    model.ask = ask
def both(*f): return {"reader": R(*f), "reviewer": R(*f)}
def STOP(q): return both(F("stop_all_contact", "our_messages", q))
def CANCEL(q): return both(F("cancel_order", "order", q))
def PAUSE(q): return both(F("pause_work", "work", q))
def GO(q): return both(F("continue_work", "work", q))
def INFO(q=""): return both(F("information", "nothing", q))
def BUY(q): return both(F("buy", "order", q))

# ---- actions
_n = [0]
def say(who, text, mid=None):
    _n[0] += 1
    try: return doors.arrive("customer_reply", who, mid or f"m{_n[0]}", text)
    except Exception as e: return {"error": str(e)[:200]}
def sent(who): return [m["text"] for m in chats.everything(who) if m["from"] == "sales"]
def items(k=None): return inbox.open_items(k)
def kinds(): return sorted(i["kind"] for i in items())
def order_for(who, wants="handle refund requests"):
    with db.tx():
        c = companies.get(who); who = customers.clean(who)
        if who not in c["people"]: c["people"].append(who)
        c["boxes"]["approver"] = {"value": "me", "quote": "only me", "by": who, "at": time.time(), "state": "answered", "ok": True, "tries": 0, "before": []}
        c["boxes"]["need"] = {"value": wants, "quote": wants, "by": who, "at": time.time(), "state": "answered", "tries": 0, "before": []}
        companies._save(who, c)
    assert orders.place(who, "delivery-harness", wants)
    return orders.current(who, "delivery-harness")["id"]
def approve(oid, sure=False):
    try: orders.decide(oid, True, sure); return "accepted"
    except Exception as e: return "refused: " + str(e)[:200]
def ST(oid): return orders.get(oid)["state"]
def drain(n=40, beat=True):
    """Let the application work as its heartbeat and workers would, without waiting for the pauses."""
    for _ in range(3 if beat else 1):
        if beat: M.heartbeat()
        for _ in range(n):
            db.run("UPDATE tasks SET run_after=0 WHERE status='pending' AND kind!='lead.plan'")
            if not M.work_once(): break
def no_lead(): enforcement.RULES["team_works_alone"] = False
def item(action, k, who=None):
    i = [i for i in items(k) if not who or i["customer"] == who][0]; page.decide_item(i["id"], action); return i
def age(who, days):
    c = chats._chat(who)
    for m in c["now"]: m["at"] = m["at"] - days * 86400
    db.run("UPDATE chats SET data=? WHERE customer_id=?", json.dumps(c), customers.find(who)["id"])

RESULTS, SUITE = [], [""]
def check(sid, name, expected, observed, ok, note=""):
    RESULTS.append(dict(id=sid, name=name, expected=expected, observed=str(observed)[:900], passed=bool(ok), note=note))
    print(("PASS " if ok else "FAIL ") + f"{sid:5} {name} | expected: {expected} | saw: {str(observed)[:420]}", flush=True)
def scenario(fn, *a):
    fresh(); CALLS.clear(); SPY.clear(); MODE.clear(); MODE["v"] = "up"; enforcement.RULES["team_works_alone"] = False; ai()
    try: fn(*a)
    except Exception as e:
        traceback.print_exc(); check(fn.__name__, "scenario could not run", "runs", f"HARNESS ERROR {type(e).__name__}: {e}", False, "harness")
OUT = Path(os.environ.get("OUT", "../results")); OUT.mkdir(exist_ok=True)
def finish(name):
    json.dump(RESULTS, open(OUT/f"{name}.json", "w"), indent=1, ensure_ascii=False)
    print(f"== {name}: {sum(r['passed'] for r in RESULTS)} of {len(RESULTS)}", flush=True)

# ---- third evaluation: everything the owner or a customer does goes through the app's real HTTP pages
import urllib.request, urllib.error
from http.server import ThreadingHTTPServer
def serve(port):
    page.PORT = port
    s = ThreadingHTTPServer(("127.0.0.1", port), page.Page); threading.Thread(target=s.serve_forever, daemon=True).start(); return s
def http(path, body=None, t=100, port=None):
    r = urllib.request.Request(f"http://127.0.0.1:{port or page.PORT}{path}", data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        q = urllib.request.urlopen(r, timeout=t); return q.status, json.loads(q.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())
def post(who, text, mid=None):
    _n[0] += 1; return http("/say", {"customer": who, "message": text, "message_id": mid or f"m{_n[0]}"})
def shown(oid): return next(o for o in http("/orders")[1] if o["id"] == oid)
def click_order(oid, yes=True, version=None, sure=False): return http("/order", {"id": oid, "yes": yes, "sure": sure, "version": version or shown(oid)["version"]})
def click(i, action, note=""): return http("/item", {"id": i["id"], "action": action, "note": note})
def BOX(box, value, quote, versus="replaces", state="answered", **k): return {"box": box, "value": value, "quote": quote, "state": state, "versus": versus, "agreed": False, "ok": True, **k}
def FORM(*b): return json.dumps({"boxes": list(b)})
def texts(): return [s["text"] for s in SPY]
def approved_waiting(who, wants="handle refund requests"):
    """An order the owner approved, through the page, while the factory cannot be reached."""
    MODE["v"] = "down"; oid = order_for(who, wants); r = click_order(oid); assert r[0] == 200 and ST(oid) == "sending", (r, ST(oid)); return oid
def back(): MODE["v"] = "up"; drain()
