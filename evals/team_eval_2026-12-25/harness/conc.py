import json, threading, time, urllib.request, tempfile, re
from http.server import ThreadingHTTPServer
from H import *
def call(path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:8500{path}", data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try: return json.loads(urllib.request.urlopen(req, timeout=120).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
page.PORT = 8500
srv = ThreadingHTTPServer(("127.0.0.1", 8500), page.Page); threading.Thread(target=srv.serve_forever, daemon=True).start()
fresh(); M.start()
people = {"ann@alpha.example":"CANARYA", "bob@bravo.example":"CANARYB", "cat@charlie.example":"CANARYC", "dan@delta.example":"CANARYD",
          "eve@echo.example":"CANARYE", "fay@foxtrot.example":"CANARYF", "gus@gmail.com":"CANARYG", "hal@gmail.com":"CANARYH"}
peak = [0]; now = [0]; lock = threading.Lock()
ai(delay=0, writer=lambda t: "Thank you. CUSTOMER SAID:\n" if False else "Thank you.\nCUSTOMER SAID: our code word is " + (re.findall(r"CANARY[A-Z]", t)[-1] if "CANARY" in t else "none"))
inner = model.ask
def slow(m, **k):
    with lock: now[0] += 1; peak[0] = max(peak[0], now[0])
    time.sleep(0.25)
    try: return inner(m, **k)
    finally:
        with lock: now[0] -= 1
model.ask = slow
out = {}
def talk(w, c, i): out[(w,i)] = call("/say", {"customer": w, "message": f"Hello, message {i}. Our code word is {c}.", "message_id": f"{w}-{i}"})
for i in (1,2,3):
    ts=[threading.Thread(target=talk, args=(w,c,i)) for w,c in people.items()]; [t.start() for t in ts]; time.sleep(0.4)
for t in threading.enumerate():
    if t is not threading.current_thread() and not t.daemon: t.join(120)
time.sleep(3)
for _ in range(60):
    if not chats.unfinished(): break
    time.sleep(1)
def leaks(canaries):
    bad = []
    for n, full, _ in CALLS:
        found = set(re.findall(r"CANARY[A-Z]", full))
        if len(found) > 1: bad.append((n, sorted(found)))
    return bad
check("K1", "isolation", "8 customers, 3 overlapping messages each: no AI prompt ever holds two customers' words", "no mixed prompt", f"ai_calls={len(CALLS)} mixed={leaks(people)[:3]}", not leaks(people))
chat_bad = [w for w,c in people.items() if set(re.findall(r"CANARY[A-Z]", json.dumps(chats.everything(w)) + json.dumps(chats.told(w)))) - {c}]
check("K2", "isolation", "No chat or long-term memory holds another customer's words", "none", chat_bad, not chat_bad)
counts = {w: (sum(m["from"]=="customer" for m in chats.everything(w)), len(sent(w)), len(chats.waiting(w))) for w in people}
check("K3", "concurrency", "Every message saved and answered, none twice", "3 saved, 1-3 replies, 0 waiting", counts, all(s==3 and 1<=r<=3 and q==0 for s,r,q in counts.values()))
threads = {c["email"]: (c["id"], c["thread_id"]) for c in customers.every()}
check("K4", "concurrency", "Each customer has its own ID and thread", "8 different", threads, len({t for _,t in threads.values()}) == 8)
check("K5", "concurrency", "At most 4 AI workers at once", "<= 4", f"peak={peak[0]}", peak[0] <= 4)
check("K6", "concurrency", "No task failed, none left", "none", [(t['kind'],t['status'],t['error']) for t in Q.every() if t['status']!='completed' and t['kind']!='lead.plan'], not [t for t in Q.every() if t['status'] in ('failed','running') and t['kind']!='lead.plan'])
# same event 10 times at once
n=len(sent("ann@alpha.example")); ts=[threading.Thread(target=lambda: call("/say", {"customer":"ann@alpha.example","message":"Are you there? CANARYA","message_id":"same"})) for _ in range(10)]; [t.start() for t in ts]; [t.join() for t in ts]; time.sleep(1)
check("K7", "duplicates", "The same event 10 times at once", "1 saved, 1 reply", f"saved={sum(m.get('id')=='same' for m in chats.everything('ann@alpha.example'))} new_replies={len(sent('ann@alpha.example'))-n}", len(sent('ann@alpha.example'))-n == 1)
# two colleagues buy at the same moment
ai(writer="ok\nPLACE ORDER: refunds", **buy("we want the pilot"))
for w in ("x1@twin.example","x2@twin.example"):
    with db.tx(): chats.add(w, {"from":"customer","text":"price?","answered":True}, {"from":"sales","text":"The price is 500 USD."})
    k_=companies.get(w)
    for name,val in (("need","refunds"),("approver","me")): k_["boxes"][name]={"value":val,"quote":val,"by":w,"at":0,"state":"answered","ok":True,"tries":0,"before":[]}
    companies._save(w,k_)
ts=[threading.Thread(target=lambda w=w: call("/say", {"customer":w,"message":"Yes, we want the pilot","message_id":w})) for w in ("x1@twin.example","x2@twin.example")]; [t.start() for t in ts]; [t.join() for t in ts]
mine=[o for o in orders.every() if "twin" in o["customer"]]
check("K8", "concurrency", "Two colleagues say yes at the same moment", "1 order", [o["customer"] for o in mine], len(mine) == 1)
json.dump(RESULTS, open("conc.json", "w"), indent=1)
srv.shutdown()

# ===== strangers at a free address that is not on the list =====
RESULTS.clear()
def y1():
    a, b = "alice@yahoo.co.uk", "bob@yahoo.co.uk"
    order_waiting(a); ai(**pause("Stop the work")); say(a, "Stop the work, my secret number is 4471.")
    ai(); say(b, "Hi, what do you sell?")
    told_b = [t for t in sent(b) if "colleague" in t.lower()]
    check("I1", "isolation", "Two strangers at yahoo.co.uk are two customers", "not one company", f"same_company={customers.company_of(a)==customers.company_of(b)} b_received={told_b[:1]} b_blocked={companies.blocked(b)[:120]}", customers.company_of(a) != customers.company_of(b))
def y2():
    a, b = "alice@yahoo.co.uk", "bob@yahoo.co.uk"
    ai(form='{"boxes":[{"box":"need","value":"refunds for my flower shop, turnover 90000","quote":"refunds for my flower shop, turnover 90000","state":"answered","versus":"new"}]}'); say(a, "We need refunds for my flower shop, turnover 90000.")
    CALLS.clear(); ai(); say(b, "Hi, what do you sell?")
    leak = [n for n, full, _ in CALLS if "turnover 90000" in full]
    check("I2", "isolation", "Stranger B's AI prompts never contain A's private words", "no leak", f"leaked_into={leak}", not leak)
for f in (y1, y2): scenario(f)
json.dump(RESULTS, open("iso.json", "w"), indent=1)
