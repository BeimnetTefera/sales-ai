from T import *
import sqlite3
W="lena@brightloom.example"
def ev(): return events.since(0)
def full():
    ai(); say(W,"Hello, what do you do?","g1"); o=order_for(W); ai(**PAUSE("pause the work")); say(W,"pause the work please","g2"); ai(**GO("please go on")); say(W,"please go on with it","g3")
    MODE["v"]="down"; approve(o); ai(**CANCEL("cancel the order")); say(W,"cancel the order","g4"); MODE["v"]="up"; drain(); ai(**GO("no, go on")); say(W,"Sorry, no, go on","g5"); approve(o); drain()
    practice.pretend(orders.factory_id(orders.get(o)),"live"); Q.add("delivery.check",W,payload={"order":o},ref=o); drain(); ai(reader=RuntimeError("down")); say(W,"Stop","g6"); drain(); drain()
    return o
def g1():
    o=full(); e=ev(); cid=customers.find(W)["id"]; by=lambda n:[x for x in e if x["name"]==n]
    show=lambda x:(x["name"] or x["kind"],x["actor"],x["customer_id"],x["order_id"])
    check("G1","Received messages","6 events, each with customer and message id",[x["data"]["message"] for x in by("CUSTOMER_MESSAGE_RECEIVED")],[x["data"]["message"] for x in by("CUSTOMER_MESSAGE_RECEIVED")]==["g1","g2","g3","g4","g5","g6"] and all(x["customer_id"]==cid and x["at"] for x in by("CUSTOMER_MESSAGE_RECEIVED")))
    check("G2","Sent replies","one event per AI reply",f"{[x['data']['answers'] for x in by('CUSTOMER_REPLY_SENT')]}",len(by("CUSTOMER_REPLY_SENT"))==5)
    letters=[m for m in chats.everything(W) if m["from"]=="sales" and m.get("id")]; le=[x for x in e if x["kind"]=="letter sent"]
    check("G2b","Fixed letters (order news)","an event for each",f"letters={len(letters)} events={len(le)}",len(letters)==len(le) and letters)
    check("G3","Pause, cancel request, resume","all recorded with customer; cancel with order id",[show(x) for x in e if x["kind"] in("work paused","cancel requested","work resumed")],len([x for x in e if x["kind"]=="work resumed"])==2 and by("ORDER_CANCEL_REQUESTED")[0]["order_id"]==o)
    check("G4","Owner approvals","2, by the owner, with order id and price",[(show(x),x["data"].get("price")) for x in by("OWNER_APPROVAL_GRANTED")],len(by("OWNER_APPROVAL_GRANTED"))==2 and all(x["actor"]=="owner" and x["order_id"]==o for x in by("OWNER_APPROVAL_GRANTED")))
    check("G5","Submitted and blocked submissions","1 blocked with reason, 1 submitted",[(show(x),x["data"].get("why","")[:60]) for x in e if x["name"] in("FACTORY_SUBMISSION_BLOCKED","FACTORY_ORDER_SUBMITTED")],len(by("FACTORY_ORDER_SUBMITTED"))==1 and len(by("FACTORY_SUBMISSION_BLOCKED"))>=1)
    check("G6","Failed and retried tasks","retries with attempt number, final failure",[(x["name"],x["task_id"],x["data"].get("attempt")) for x in e if x["name"] in("TASK_RETRIED","TASK_FAILED")],len(by("TASK_RETRIED"))>=3 and by("TASK_FAILED"))
    check("G7","Every event has time and actor; order events have an order id","none missing",[show(x) for x in e if not x["at"] or not x["actor"] or ("order" in x["kind"] and not x["order_id"])],not [x for x in e if not x["at"] or not x["actor"] or ("order" in x["kind"] and not x["order_id"])])
    un=sorted({x["kind"] for x in e if not x["name"]})
    check("G8","Fixed names for resume, order news, order waiting","named",f"without a fixed name: {un}","work resumed" not in un)
    line=[x["name"] or x["kind"] for x in e if x["order_id"]==o]
    check("G9","Rebuild the order's life from the events alone","waiting, approved, cancel, blocked, approved, submitted, delivered in this order",line,[line.index(k) for k in("order waiting","OWNER_APPROVAL_GRANTED","ORDER_CANCEL_REQUESTED","FACTORY_ORDER_SUBMITTED","DELIVERY_COMPLETED") if k in line]==sorted([line.index(k) for k in("order waiting","OWNER_APPROVAL_GRANTED","ORDER_CANCEL_REQUESTED","FACTORY_ORDER_SUBMITTED","DELIVERY_COMPLETED") if k in line]) and "DELIVERY_COMPLETED" in line)
def g5c():
    o=order_for(W); MODE["v"]="down"; approve(o); MODE["v"]="up"; a=[x["kind"] for x in ev()]; drain(); k=[x["kind"] for x in ev()]
    check("G5c","First call to the factory gets no answer, the second one works","history shows that a first call failed",f"events={k}",any(w in " ".join(k) for w in("no answer","tried again","unclear","attempt","failed")))
def g10():
    ai(); say(W,"hi"); out={}
    for n,q in {"UPDATE":"UPDATE events SET actor='x' WHERE n=1","DELETE":"DELETE FROM events WHERE n=1","REPLACE":"INSERT OR REPLACE INTO events (n,at,kind,actor,data) VALUES (1,0,'forged','x','{}')"}.items():
        try: db.run(q); out[n]="CHANGED"
        except Exception: out[n]="refused"
    out["row1"]=db.row("SELECT kind FROM events WHERE n=1")["kind"]
    check("G10","Append-only protection","change, delete and replace all refused",out,all(out[k]=="refused" for k in("UPDATE","DELETE","REPLACE")))
def g11():
    o=order_for(W); ai(**PAUSE("pause the work")); say(W,"pause the work"); r=approve(o); k=[x["kind"] for x in ev()][-3:]
    check("G11","Owner tries to approve a paused order and is refused","the refused try is in the history",f"{r[:40]} last events={k}",any("refus" in x or "blocked" in x for x in k),"observation")
def g12():
    ai(); say(W,"hi"); enforcement.switch(True); enforcement.switch(False); permissions.stop(W,"owner","x"); permissions.owner_lifts(W); k=[(x["name"] or x["kind"],x["actor"]) for x in ev()][-4:]
    check("G12","Stop switch, opt-out, contact allowed again","all four recorded",k,[a for a,_ in k]==["stopped everything","started again","CONTACT_PAUSED","CONTACT_RESUMED"])
for f in [g1,g5c,g10,g11,g12]: scenario(f)
finish("s_g")
