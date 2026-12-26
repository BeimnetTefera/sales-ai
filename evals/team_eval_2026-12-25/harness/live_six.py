import json, threading, time, urllib.request, re, collections
from http.server import ThreadingHTTPServer
from H import *
T = fresh()
page.PORT = 8800
srv = ThreadingHTTPServer(("127.0.0.1", 8800), page.Page); threading.Thread(target=srv.serve_forever, daemon=True).start(); M.start()
def call(path, body):
    req = urllib.request.Request(f"http://127.0.0.1:8800{path}", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=300).read())
# who -> (first message, unique marker, second message, expected)
P = {"amy@aster.example": ("We run Aster Candles and need refund requests handled, about 41 a week.", "Aster", "Scratch my address off, for good.", "closed"),
     "ben@birch.example": ("We run Birch Teas and need exchange requests handled, about 52 a week.", "Birch", "Is this something you can do for exchanges too?", "open"),
     "cleo@cedar.example": ("We run Cedar Socks and need return requests handled, about 63 a week.", "Cedar", "Alright, sign us up for the pilot at that price. I decide alone.", "order"),
     "cora@cedar.example": ("Hi, I also work at Cedar. We need invoice requests handled.", "Cedar", "Hold the build until our audit is over.", "paused"),
     "dev@dune.example": ("We run Dune Maps and need address-change requests handled, about 74 a week.", "Dune", "No newsletters please. How long does a build take?", "nooffers"),
     "eli@elm.example": ("We run Elm Frames and need cancellation requests handled, about 85 a week.", "Elm", "What would happen if we cancelled halfway?", "open")}
times = {}; errs = []
def send(w, text, k):
    t = time.time()
    try: r = call("/say", {"customer": w, "message": text, "message_id": f"{w}-{k}"}); 
    except Exception as e: r = {"error": str(e)}
    times[(w, k)] = round(time.time() - t, 1)
    if r.get("why") or r.get("error"): errs.append((w, k, r.get("why") or r.get("error")))
start = time.time()
for k in (0, 1):
    ts = [threading.Thread(target=send, args=(w, P[w][0 if k == 0 else 2], k)) for w in P]; [t.start() for t in ts]; [t.join() for t in ts]
    print("round", k + 1, "done", round(time.time() - start), "s", flush=True)
for _ in range(90):
    if not [w for w in chats.unfinished() if not permissions.closed(w)]: break
    time.sleep(2)
out = {w: {"contact": permissions.closed(w), "waiting": len(chats.waiting(w)), "replies": len(sent(w)), "seconds": [times[(w, 0)], times[(w, 1)]]} for w in P}
print(json.dumps(out, indent=1))
markers = {"Aster", "Birch", "Cedar", "Dune", "Elm"}
calls = [json.loads(l) for l in trace.FILE.read_text().splitlines()]
mixed = []
for c in calls:
    if c["step"] != "ai call": continue
    text = " ".join(m["content"] for m in c.get("saw", []) if m["role"] != "system" or True)
    f = {m for m in markers if re.search(rf"\b{m}\b", text)}
    if len(f) > 1: mixed.append((c.get("agent"), c.get("customer"), sorted(f)))
leak = [(w, m) for w in P for t in sent(w) for m in markers - {P[w][1]} if re.search(rf"\b{m}\b", t)]
print("mixed prompts", mixed[:5], "leaks in replies", leak)
print("errors", errs[:6])
print("orders", [(o["customer"], o["state"]) for o in orders.every()], "cedar blocked:", companies.blocked("cleo@cedar.example")[:150])
print("forms", {d: {k: v.get("value") for k, v in companies.get("x@" + d)["boxes"].items()} for d in ("aster.example", "birch.example", "cedar.example", "dune.example", "elm.example")})
print("no_offers dune", permissions.no_offers("dev@dune.example"))
for w in P: print("---", w, "|", sent(w)[-1][:260].replace("\n", " ") if sent(w) else "(nothing)")
print("tasks", collections.Counter((t["kind"], t["status"]) for t in Q.every(last=200)))
print("ai calls", sum(c["step"] == "ai call" for c in calls), "errors", collections.Counter((c.get("agent"), c.get("error", "")[:90]) for c in calls if c["step"] == "ai call" and c.get("error")),
      "backup", collections.Counter(c.get("model") for c in calls if c.get("first_tries_failed")))
srv.shutdown()
