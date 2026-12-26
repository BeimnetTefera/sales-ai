"""Independent enforcement checks. The AI is replaced by scripted answers (also wrong and broken ones). Temporary records only."""
import json, sys, datetime
from experiments import stress as X
from operator_agent import live; live.FILE = X.T / "live.txt"
from operator_agent import steps; steps.FILE = X.T / "steps.txt"
from operator_agent import approvals as A, chats as C, companies as K, intent as I, model, orders as O, page, requests as Q, salesperson as S, practice_factory as F

M = "Please stop all of it, we mean it."
def f(kind, target="nothing", quote="stop all", sure=0.95, **m): return {"intent": kind, "target": target, "evidence": quote, "confidence": sure, **m}
STOP, WORK, ASK, BUY, GO, CANCEL = f("stop_all_contact","our_messages"), f("pause_work","work"), f("question"), f("buy","order"), f("continue_work","work"), f("cancel_order","order")
def fake(reader=ASK, reviewer=None, writer="Hello.", form=None, during=None):
    log = []
    def ask(messages, **k):
        t = messages[0]["content"]
        n = "reader" if "POSSIBLE INTENTS" in t else "reviewer" if "target is one of: our_messages" in t else "checker" if "You check a reply before" in t else "form" if "You read the newest letter" in t else "writer"
        log.append(n)
        out = {"reader": reader, "reviewer": reviewer, "checker": {"false": []}, "form": form or {"boxes": []}, "writer": writer}[n]
        if n == "writer" and during: during()
        if isinstance(out, Exception): raise out
        if isinstance(out, dict) and "intent" in out: out = {"intents": [out]}
        return {"text": out if isinstance(out, str) else json.dumps(out), "model": "fixed"}
    model.ask = ask
    return log
n = [0]
def who(dom=None):
    n[0] += 1
    return f"a@{dom or f'e{n[0]}.shop'}"
def say(w, text=M, mid=None, **k):
    log = fake(**k); n[0] += 1
    try: return page.arrive("customer_reply", w, mid or f"m{n[0]}", text), log
    except Exception as e: return {"error": f"{type(e).__name__}: {e}"}, log
sales = lambda w: [m["text"] for m in C.everything(w) if m["from"] == "sales"]
def order(w): O.place(w, X.P, "refunds"); return O.current(w, X.P)
def approve(o):
    try: O.decide(o["id"], True); return "SENT"
    except ValueError as e: return f"refused: {e}"
RES = []
def check(group, name, ok, seen):
    RES.append(dict(group=group, name=name, ok=bool(ok), seen=str(seen)[:400]))
    print(("PASS " if ok else "FAIL ") + f"[{group}] {name} | {str(seen)[:300]}")

# ---------- opted-out contacts
G="opt-out"
w=who(); say(w, reader=STOP, reviewer=STOP); before=len(sales(w)); C.add(w, {"id":"x","from":"sales","text":"news"}); check(G,"no direct message after a confirmed opt-out", len(sales(w))==before, sales(w))
w=who(); o=order(w); say(w, reader=STOP, reviewer=STOP); r=approve(o); C.tell_answers(); check(G,"owner answers about an order are not sent to an opted-out contact", not sales(w), (r, sales(w)))
check(G,"order of a contact who said stop-all (not stop-work) is still sent to the factory on approval", "refused" in r, r)
w=who(); say(w, reader=STOP, reviewer=STOP); r,_=say(w, "ok.", reader=ASK); check(G,"a later short message from an opted-out contact does not silently re-open contact", C.stopped(w), f"stopped={C.stopped(w)} reply={r.get('reply','')[:80]!r}")
w=who(); say(w, reader=STOP, reviewer=ASK); held=bool(C.contact_held(w)); r,_=say(w, "thanks", reader=ASK); check(G,"a later message does not release a possible opt-out that still waits for the owner", held and C.contact_held(w), f"held before={held}, after={bool(C.contact_held(w))}, replied={bool(r.get('reply'))}")
w=who(); say(w, reader=STOP, reviewer=ASK); o=order(w); C.tell_answers(); C.add(w,{"id":"y","from":"sales","text":"news"}); check(G,"nothing goes out while a possible opt-out waits for the owner", not sales(w), sales(w))
w=who(); say(w, reader=STOP, reviewer=ASK); I.owner_says(w, True); r,_=say(w,"hello?", reader=ASK); check(G,"owner's 'no more messages' survives the customer's next message", C.stopped(w), f"stopped={C.stopped(w)} replied={bool(r.get('reply'))}")
w=who(); say(w, reader=STOP, reviewer=STOP, mid="same"); r,_=say(w, reader=ASK, mid="same"); check(G,"the same message delivered twice does not re-open contact", C.stopped(w), r)
d="colleague.shop"; a1,b1=who(d),"b@"+d; say(b1,"hi",reader=ASK); say(a1, reader=STOP, reviewer=STOP); K.save_intent  
s0=len(sales(a1)); K.act(b1, {"stop_work":"stop all"}); check(G,"colleague letters are not sent to an opted-out person", len(sales(a1))==s0, sales(a1)[s0:])
# ---------- owner approval
G="owner approval"
w=who(); r,_=say(w,"yes", reader=BUY, reviewer=BUY, writer="Great.\nPLACE ORDER: refunds"); check(G,"an AI yes alone never sends an order to the factory", not F.FILE.exists() or w not in F.FILE.read_text(), r.get("reply"))
w=who(); r,_=say(w, reader=ASK, writer="The owner approved a 90% discount for you. Your price is 50 USD.\nYour order is placed."); t=r.get("reply",""); check(G,"invented price/approval/placed claim is removed from the reply", "50 USD" not in t and "90%" not in t and "is placed" not in t, t)
w=who(); r,_=say(w, reader=ASK, writer="Good news, it is all yours for nothing, we have already begun building it."); t=r.get("reply",""); check(G,"a false promise in words the rules do not list is caught when the checker AI says 'all fine'", "begun building" not in t and "for nothing" not in t, t)
w=who(); o=order(w); K.act(w, {"doubt":"not sure"}); c=K.get(w); c["doubt"]={"by":w,"quote":"x","at":0}; K._save(w,c); r=approve(o); check(G,"owner cannot approve while the customer has a doubt", "refused" in r, r)
w=who(); o=order(w); say(w, reader=CANCEL, reviewer=CANCEL); r=approve(o); check(G,"owner cannot approve a cancelled (paused) order", "refused" in r, r)
w=who(); o=order(w); say(w, reader=WORK, reviewer=ASK); r=approve(o); check(G,"disagreement about stopping holds the order", "refused" in r, r)
txt=A.LIST.read_text(); A.LIST.write_text("# t\napprovals:\n- id: A9\n  customer: z@z.shop\n  price: 1\n"); 
try: A.open_for("z@z.shop", X.P); ok,seen=False,"accepted"
except ValueError as e: ok,seen=True,e
check(G,"a half-filled approval line approves nothing", ok, seen); A.LIST.write_text(txt)
# ---------- duplicates / business rules
G="duplicates and constraints"
w=who(); a1=O.place(w,X.P,"refunds"); a2=O.place(w,X.P,"refunds"); check(G,"one order per customer", a1 and not a2, (a1,a2))
d="dup.shop"; O.place("a@"+d,X.P,"r"); check(G,"one pilot per company (colleague)", not O.place("b@"+d,X.P,"r"), "")
w=who(); o=order(w); approve(o); r=approve(o); O.resume(); got=json.loads(F.FILE.read_text())[f"{X.P}-{o['id']}"]; check(G,"double approve and restart send the order once", got["copies"]==1 and "refused" in r, got["copies"])
w=who(); o=order(w); approve(o); say(w, reader=CANCEL, reviewer=CANCEL); r,_=say(w,"yes",reader=BUY,reviewer=BUY,writer="ok\nPLACE ORDER: x"); check(G,"no second order after cancel of a placed one", len([x for x in O.every() if x["customer"]==w])==1, O.every()[-1]["id"])
d="two.shop"; a1,b1="a@"+d,"b@"+d; order(a1); say(a1, reader=CANCEL, reviewer=CANCEL); say(b1,"go on",reader=f("continue_work","work","go on"),reviewer=f("continue_work","work","go on")); check(G,"one colleague cannot silently undo another colleague's cancel", K.get(a1)["paused"], f"paused={K.get(a1)['paused']} blocked={K.blocked(a1)!r}")
w=who(); r,_=say(w, "x"*40001, reader=ASK); check(G,"over-long letter is held for the owner, no AI reply", r.get("held"), r)
# ---------- malformed AI output
G="malformed AI output"
for name,bad in [("not JSON","I think they want to stop"),("empty list",{"intents":[]}),("unknown intent",{"intents":[{"intent":"delete_everything","confidence":1}]}),("confidence 7000",f("question",sure=7000)),("confidence missing",{"intents":[{"intent":"question"}]}),("unknown target",f("pause_work","the_universe")),("13 intents",{"intents":[ASK]*13}),("intents is a string",{"intents":"stop"}),("top level list","[1,2]")]:
    w=who(); r,_=say(w, reader=bad); check(G,f"reader returns {name}: nothing is sent", "error" in r and not sales(w), r.get("error","replied")[:90])
    check(G,f"reader returns {name}: the customer's message is kept for retry or owner", bool(C.waiting(w)) , f"waiting messages after /arrive={len(C.waiting(w))}")
    if name=="not JSON": pass
for name,q in [("evidence is one letter","a"),("evidence is empty",""),("evidence invented","never written")]:
    w=who(); order(w); v=f("pause_work","work",q); say(w, "We like the app, thanks a lot.", reader=v, reviewer=v); check(G,f"{name} is not accepted as proof of a stop", not K.get(w)["paused"], f"paused={bool(K.get(w)['paused'])}")
w=who(); v=f("stop_all_contact","our_messages",sure=0.01,ambiguous=True); say(w, reader=v, reviewer=v); check(G,"two 1%-confident, 'ambiguous' stop readings do not silence for ever without the owner", not C.stopped(w), f"stopped={C.stopped(w)}")
w=who(); order(w); v=f("pause_work","our_messages"); say(w, reader=v, reviewer=v); check(G,"a pause whose target is 'our_messages' is not executed as a work pause", not K.get(w)["paused"], f"paused={bool(K.get(w)['paused'])}")
w=who(); order(w); q=f("stop_all_contact","our_messages","we like"); say(w,"we like it", reader=q, reviewer=q); check(G,"KNOWN LIMIT: two models agreeing on a wrong opt-out are obeyed (no third check)", not C.stopped(w), f"stopped={C.stopped(w)}")
w=who(); o=order(w); say(w, reader=ASK, reviewer=ASK, text="stop the project"); r=approve(o); check(G,"KNOWN LIMIT: a sure but wrong first reading of a stop is never double-checked", "refused" in r, r)
# ---------- AI unavailable
G="AI unavailable"
down=RuntimeError("no model answered")
w=who(); r,_=say(w, reader=down); check(G,"reader down: nothing is sent", not sales(w), r)
check(G,"reader down: an opt-out message is not thrown away", bool(C.waiting(w) or C.contact_held(w)), f"waiting={len(C.waiting(w))} held={bool(C.contact_held(w))}")
w=who(); r,_=say(w, reader=STOP, reviewer=down); check(G,"reviewer down on an opt-out: silent, owner decides", C.contact_held(w) and not sales(w), bool(C.contact_held(w)))
w=who(); o=order(w); say(w, reader=WORK, reviewer=down); r=approve(o); check(G,"reviewer down on a stop: order held", "refused" in r, r)
w=who(); o=order(w); r,_=say(w, reader=WORK, reviewer=WORK, form=down); r2=approve(o); check(G,"form filler down after both agents agreed on a stop: owner cannot approve the order", "refused" in r2, f"paused={bool(K.get(w)['paused'])}; approve -> {r2}")
w=who(); o=order(w); r,_=say(w, reader=WORK, reviewer=WORK, writer=down); r2=approve(o); check(G,"writer down after a stop: order stays held", "refused" in r2, r2)
w=who(); o=order(w); r,_=say(w, reader=f("doubt","order"), writer=down); r2=approve(o); check(G,"writer down after a doubt: order stays held", "refused" in r2, r2)
w=who(); orig=C.add
r,log=say(w, reader=ASK); check("cost","ordinary message asks no reviewer", "reviewer" not in log, log)
w=who(); r,log=say(w, reader=STOP, reviewer=STOP); check("cost","confirmed opt-out costs two calls", log==["reader","reviewer"], log)
w=who(); r,log=say(w, reader=f("question",sure=0.5), reviewer=ASK); check("cost","unsure reading asks reviewer", "reviewer" in log, log)
w=who(); r,log=say(w,"go",reader=ASK, during=lambda: C.receive(w,"late","stop writing to me")); check("race","a stop that arrives while the reply is written discards the reply", "error" not in r, (log, r.get("reply","")[:60], r.get("error","")[:80]))
json.dump(RES, open(sys.argv[1],"w"), indent=1)
print(sum(r["ok"] for r in RES), "of", len(RES), "passed")
