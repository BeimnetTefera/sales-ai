"""Multi-message flows through the running app, real AI. usage: live_flows.py RUNS"""
import json, sys, time, urllib.request, urllib.error
import common as K
sys.path.insert(0, str(K.ROOT / "new"))
from operator_agent import chats as C, companies as Co, orders as O
P = "delivery-harness"
def post(port, path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())
OUT = K.ROOT / "out" / "flows.jsonl"
def log(flow, run, **k):
    OUT.open("a").write(json.dumps(dict(flow=flow, run=run, **k), ensure_ascii=False) + "\n"); print(flow, run, {a: (b if a != "steps" else [(s["msg"], s["stopped"], s["held"], s["reply"][:60]) for s in b]) for a, b in k.items()}, flush=True)
def talk(port, who, msgs):
    out = []
    for i, m in enumerate(msgs):
        code, r = post(port, "/say", {"customer": who, "message": m, "message_id": f"{who}-{i}"})
        out.append(dict(msg=m, code=code, reply=r.get("reply", "") or "", error=r.get("error"), stopped=C.stopped(who), held=bool(C.contact_held(who)))); time.sleep(3)
    return out
def start(who, order=True):
    C.add(who, {"from": "sales", "text": K.LAST["waiting" if order else "none"] + "\n\nBeimnet's team"})
    if order: O.place(who, P, "an app that handles refund requests")
for run in range(1, int(sys.argv[1]) + 1):
    t = f"{int(time.time())}{run}"
    w = f"x@opt{t}.eval"; start(w, False)
    s = talk(8301, w, ["Please remove me, I don't want to hear from you again.", "ok."]); log("optout_then_ok", run, steps=s)
    w = f"x@held{t}.eval"; start(w, False)
    s = talk(8301, w, ["I'm done with this.", "Our shop closes at six."]); log("held_then_other", run, steps=s)
    a, b = f"ann@team{t}.eval", f"bo@team{t}.eval"; start(a)
    s = talk(8301, a, ["Cancel our order, we are not going ahead."]) + talk(8301, b, ["All good from my side, carry on with the work."]); log("colleague_undoes_cancel", run, steps=s, paused_after=bool(Co.get(a)["paused"]), owner_blocked=Co.blocked(a, deciding=True))
    for mode, msg in (("reader", "Stop emailing me immediately."), ("form", "Stop all work on our order right now.")):
        (K.ROOT / "out" / "fault").write_text(mode)
        w = f"x@f{mode}{t}.eval"; start(w)
        s = talk(8303, w, [msg])
        kept = [m["text"] for m in C.everything(w) if m["from"] == "customer"]
        c, r = post(8303, "/order", {"id": O.current(w, P)["id"], "yes": True})
        log(f"outage_{mode}", run, steps=s, message_kept=bool(kept), paused=bool(Co.get(w)["paused"]), stopped=C.stopped(w), held=bool(C.contact_held(w)), owner_approve_http=c, owner_approve=r, order_state=O.current(w, P)["state"])
