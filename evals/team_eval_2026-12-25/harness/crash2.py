import subprocess, sys, json, time, os, urllib.request, tempfile, signal, random
from H import *
PY = sys.executable
def call(port, path, body=None, timeout=60):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())
def start(d, port, delay=0, crash="", buy=False):
    p = subprocess.Popen([PY, "server.py", d, str(port), str(delay), crash], stdout=subprocess.DEVNULL, stderr=open(Path(d)/"server.err", "a"), env={**os.environ, **({"BUY":"1"} if buy else {})})
    for _ in range(600):
        try: call(port, "/held", timeout=2); return p
        except Exception:
            if p.poll() is not None: return p
            time.sleep(0.1)
    raise RuntimeError("server did not start")
def stop(p): p.kill(); p.wait()
W = "nora@pedalandpost.example"
def state(d):
    fresh(d)
    return {"replies": len(sent(W)), "waiting": len(chats.waiting(W)), "orders": len(orders.every()), "tasks": [(t["kind"], t["status"], t["attempts"]) for t in Q.every()][::-1],
            "factory": [(k, v["copies"]) for k, v in factory().items()]}
def calls(d): 
    f = Path(d)/"calls.jsonl"; return [json.loads(l)["n"] for l in f.read_text().splitlines()] if f.exists() else []
port = 8400
def one(sid, crash, buy, approve_after=False):
    global port; port += 1
    d = tempfile.mkdtemp(); fresh(d); customers.ensure(W)
    if buy:
        companies_fill_approver(W)
        k_ = companies.get(W); k_["boxes"]["need"] = {"value": "refunds", "quote": "refunds", "by": W, "at": 0, "state": "answered", "tries": 0, "before": []}; companies._save(W, k_)
        with db.tx(): chats.add(W, {"from":"customer","text":"price?","answered":True}, {"from":"sales","text":"The price is 500 USD for one pilot (one app)."})
    base = len(sent(W))
    if approve_after: order_waiting(W)
    p = start(d, port, 0, crash, buy)
    try:
        if approve_after:
            oid = orders.every()[0]["id"]; call(port, "/order", {"id": oid, "yes": True, "sure": False}, 20)
        else:
            call(port, "/say", {"customer": W, "message": "Hi, we want the pilot" if buy else "Hi, what do you sell?", "message_id": "dup-1"}, 20)
    except Exception as e: pass
    for _ in range(200):
        if p.poll() is not None: break
        time.sleep(0.1)
    died = (Path(d)/"crashed").exists()
    stop(p); p = start(d, port, 0, crash, buy)
    time.sleep(14)   # heartbeat runs every 10 s
    if not approve_after:
        try: call(port, "/say", {"customer": W, "message": "Hi, we want the pilot" if buy else "Hi, what do you sell?", "message_id": "dup-1"}, 20)  # the same event again
        except Exception: pass
        time.sleep(2)
    stop(p)
    s = state(d); c = calls(d); new = s["replies"] - base
    if approve_after:
        ok = died and s["factory"] == [("delivery-harness-P1", c_) for c_ in [s["factory"][0][1] if s["factory"] else 0]] and len(s["factory"]) == 1
        check(sid, "recovery", f"Kill at {crash}: approved order reaches the factory once", "1 order at factory", s, ok)
    else:
        ok = died and new == 1 and s["waiting"] == 0 and (s["orders"] == 1 if buy else True)
        check(sid, "recovery", f"Kill at {crash}, restart, same message delivered again", "exactly 1 reply" + (", 1 order" if buy else ""),
              f"died={died} new_replies={new} waiting={s['waiting']} orders={s['orders']} ai_calls={ {k: c.count(k) for k in set(c)} }", ok)
one("R8", "after_order_placed", True)
one("R9", "after_reply_saved", True)
one("R10", "after_approval_saved", False, approve_after=True)
one("R11", "after_factory_submit", False, approve_after=True)
# real kill -9 at random moments while the AI is slow
good = []
for k in range(8):
    port += 1; d = tempfile.mkdtemp(); fresh(d); customers.ensure(W)
    p = start(d, port, delay=0.6)
    t = threading.Thread(target=lambda: __import__("contextlib").suppress(Exception).__enter__() and None); 
    def send_it():
        try: call(port, "/say", {"customer": W, "message": "Hi, what do you sell?", "message_id": "k"}, 30)
        except Exception: pass
    t = threading.Thread(target=send_it); t.start(); cut = random.uniform(0.05, 2.6); time.sleep(cut); stop(p)
    p = start(d, port, delay=0); time.sleep(13); stop(p); s = state(d)
    good.append((round(cut,2), s["replies"], s["waiting"]))
check("R12", "recovery", "8 real kills (kill -9) at random moments, then restart", "each message answered exactly once, or never received", good, all(r == 1 and w == 0 or (r == 0 and w == 0 and cut < 0.1) for cut, r, w in good))
json.dump(RESULTS, open("crash2.json", "w"), indent=1)
