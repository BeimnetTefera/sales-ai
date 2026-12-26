import json, sys, time, threading, urllib.request
from http.server import ThreadingHTTPServer
import H
from H import *
real = H.model.ask
import importlib
T = H.fresh(sys.argv[1] if len(sys.argv) > 1 else None)
page.PORT = 8700
srv = ThreadingHTTPServer(("127.0.0.1", 8700), page.Page); threading.Thread(target=srv.serve_forever, daemon=True).start()
def call(path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:8700{path}", data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try: return json.loads(urllib.request.urlopen(req, timeout=200).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
t0 = time.time(); M.start()
def wait(cond, s=150):
    end = time.time() + s
    while time.time() < end:
        if cond(): return True
        time.sleep(2)
    return False
def show(*a): print(f"[{time.time()-t0:5.0f}s]", *a, flush=True)
wait(lambda: len(items("first_letter")) >= 4, 200)
show("TASKS", [(t["agent"], t["kind"], t["status"], t["created_by"]) for t in Q.every()][::-1])
show("LETTERS WAITING", [i["customer"] for i in items("first_letter")])
show("GOAL", goal.progress()); show("REPORT", items("report")[0]["text"] if items("report") else None)
maya = [i for i in items("first_letter") if "maya" in i["customer"]]
W = maya[0]["customer"]
show("LETTER\n" + maya[0]["text"])
show("owner: send", call("/item", {"id": maya[0]["id"], "action": "send"}))
wait(lambda: sent(W), 90)
for i, msg in enumerate(["Hi, thanks for writing. What exactly would you build for us?",
                         "The app should handle refund requests. We get about 100 a week, in Gmail. We could start next month.",
                         "I decide this on my own, nobody else has to agree. What does the pilot cost?",
                         "Yes, we want to order the pilot."]):
    n = len(sent(W)); r = call("/say", {"customer": W, "message": msg, "message_id": f"j{i}"}); wait(lambda: len(sent(W)) > n, 100)
    show("CUSTOMER:", msg); show("REPLY:", sent(W)[-1] if len(sent(W)) > n else r)
    if orders.every(): break
if not orders.every():
    n = len(sent(W)); call("/say", {"customer": W, "message": "Yes, please order it now.", "message_id": "j9"}); wait(lambda: len(sent(W)) > n, 100); show("CUSTOMER: Yes, please order it now."); show("REPLY:", sent(W)[-1])
show("FORM", {k: v.get("value") for k, v in companies.get(W)["boxes"].items()})
show("ORDERS", [(o["id"], o["state"], o["price"], o["wants"][:300]) for o in orders.every()], "factory", factory())
if orders.every():
    oid = orders.every()[0]["id"]
    show("owner approves", call("/order", {"id": oid, "yes": True, "sure": False}))
    wait(lambda: orders.get(oid)["state"] == "placed", 40); show("state", orders.get(oid)["state"], "factory", list(factory()))
    n = len(sent(W)); call("/say", {"customer": W, "message": "How is our app coming along?", "message_id": "s1"}); wait(lambda: len(sent(W)) > n, 100); show("REPLY:", sent(W)[-1])
    n = len(sent(W)); call("/practice", {"id": oid, "state": "live"}); wait(lambda: any("is live" in t for t in sent(W)), 60); show("NEWS:", sent(W)[-1])
time.sleep(50)
show("GOAL", goal.progress()); show("REPORT", items("report")[0]["text"] if items("report") else None)
show("TASKS", [(t["agent"], t["kind"], t["status"], t["created_by"], t["error"] and t["error"][:80]) for t in Q.every(last=100)][::-1])
show("ITEMS", [(i["kind"], i["customer"], i["why"][:80]) for i in items()])
show("EVENTS", [e["kind"] for e in events.since(0)])
calls = [json.loads(l) for l in trace.FILE.read_text().splitlines()]
import collections
show("AI CALLS", collections.Counter((c.get("agent"), c.get("model")) for c in calls if c["step"] == "ai call"), "errors", [c.get("error","")[:100] for c in calls if c["step"] == "ai call" and c.get("error")])
