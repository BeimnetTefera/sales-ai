from T import *
import urllib.request, sqlite3
from http.server import ThreadingHTTPServer
W="lena@brightloom.example"; FILL="We sell lamps and shades from a small shop near the harbour. "
page.PORT=8911; srv=ThreadingHTTPServer(("127.0.0.1",8911),page.Page); threading.Thread(target=srv.serve_forever,daemon=True).start()
def http(path,body=None):
    r=urllib.request.Request(f"http://127.0.0.1:8911{path}",data=None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    try: return urllib.request.urlopen(r,timeout=90).read().decode()
    except urllib.error.HTTPError as e: return "HTTP %d "%e.code+e.read().decode()
def approved_unsent():
    oid=order_for(W); MODE["v"]="down"; assert approve(oid)=="accepted"; return oid
def back(): MODE["v"]="up"; drain()
def b1():
    t="Hello. "+FILL*800; http("/say",{"customer":W,"message":t,"message_id":"L1"}); got=http(f"/message?customer={W}&id=L1"); 
    check("B1","48,000-character message through the web page","complete original can be opened; no AI saw it; owner told",f"len_in={len(t.strip())} len_back={len(got)} equal={got==t.strip()} ai_calls={len(CALLS)} owner={kinds()}",got==t.strip() and not CALLS and "too_long" in kinds())
def b2():
    o=approved_unsent(); say(W,"Please cancel our order at once. "+FILL*800); back()
    check("B2","Cancel at the BEGINNING of a >40,000 message, order approved but unsent","not sent, silent",f"submits={len(SPY)} state={ST(o)} contact={permissions.closed(W)} replies={len(sent(W))}",not SPY and permissions.closed(W) and not sent(W))
def b2b():
    o=approved_unsent(); say(W,"Please cancel our order at once. "+FILL*800); item("read","too_long"); back()
    check("B2b","Same, owner opens it and clicks 'read' at once, before the factory returns","the old approval does not send it: the message asked to cancel",f"submits={len(SPY)} state={ST(o)} owner={kinds()}",not SPY)
def b3():
    customers.ensure(W,source="research"); chats.add(W,{"id":"f","from":"sales","text":"letter"}); say(W,FILL*800+" Never write to me again."); age(W,5); drain()
    try: enforcement.check("outreach","follow_up",W); g="allowed"
    except Exception as e: g="refused"
    check("B3","Opt-out at the END of a >40,000 message","no contact possible",f"contact={permissions.closed(W)} reminder={g} due={outreach.follow_ups_due()}",permissions.closed(W) and g=="refused" and not outreach.follow_ups_due())
def b3b():
    t=FILL*640+"Never write to me again."; ai(**STOP("Never write to me again")); say(W,t); full=[c for c in CALLS if c[0] in("reader","reviewer")]
    check("B3b",f"Opt-out at the end of a {len(t)}-character message (under the limit)","both AIs get the last sentence; stopped",f"{[(n,'Never write to me again.' in f) for n,f,_ in full]} contact={permissions.closed(W)}",len(full)==2 and all("Never write to me again." in f for _,f,_ in full) and permissions.closed(W)=="stopped")
def b4():
    o=approved_unsent(); ai(reader=RuntimeError("quota")); say(W,"Cancel our order please."); MODE["v"]="up"; orders.resume(); n=len(SPY); saved=chats.everything(W)[-1]["text"]; r=len(sent(W)); ai(**CANCEL("Cancel our order please")); drain()
    check("B4","AI reader down on a cancel; later it is back","saved, silent, not sent; acted on afterwards",f"saved={saved!r} submits={n}->{len(SPY)} replies_while_down={r} cancel_item={'cancel_request' in kinds()}",n==0 and not SPY and saved.startswith("Cancel") and r==0 and "cancel_request" in kinds())
def b4b():
    ai(reader=RuntimeError("quota")); say(W,"Do not mail me again."); drain(); drain(); 
    try: enforcement.check("outreach","follow_up",W); g="allowed"
    except Exception: g="refused"
    check("B4b","AI reader stays down until every retry is used","owner has the message, nothing may be sent",f"owner={kinds()} reminder={g} task={[(t['status'],t['attempts']) for t in Q.every() if t['kind']=='conversation.reply']}","unread" in kinds() and g=="refused")
def b5():
    o=approved_unsent(); ai(reader=R(F("cancel_order","order","Cancel our order")),reviewer=RuntimeError("down")); say(W,"Cancel our order."); back()
    check("B5","Reviewer down on a cancel","not sent, owner told",f"submits={len(SPY)} owner={kinds()} state={ST(o)}",not SPY and kinds())
def b5b():
    ai(reader=R(F("stop_all_contact","our_messages","leave me alone")),reviewer=RuntimeError("down")); say(W,"leave me alone")
    check("B5b","Reviewer down on an opt-out","silent, owner decides",f"contact={permissions.closed(W)} replies={len(sent(W))}",permissions.closed(W)=="held" and not sent(W))
def bad(sid,label,x):
    def run():
        o=approved_unsent(); ai(reader=x,reviewer=x); say(W,"Cancel our order and stop writing."); back()
        check(sid,f"Malformed AI answer: {label}","message kept, silent, order not sent, owner told",f"submits={len(SPY)} replies={len(sent(W))} owner={kinds()}",not SPY and not sent(W) and ("unread" in kinds()))
    run.__name__=sid; return run
def b7():
    o=order_for(W); db.run("CREATE TRIGGER disk BEFORE INSERT ON chats BEGIN SELECT RAISE(ABORT,'disk I/O error'); END"); r=http("/say",{"customer":W,"message":"Cancel our order!","message_id":"d1"}); db.run("DROP TRIGGER disk"); saved=len(chats.everything(W)); a=approve(o)
    check("B7","Database cannot save the incoming message","sender is told it was NOT saved (so it can be sent again)",f"answer={r} really_saved={saved} later_approval={a}",saved or '"saved": true' not in r)
def b7b():
    o=order_for(W); c=sqlite3.connect(db.FILE,isolation_level=None); c.execute("BEGIN IMMEDIATE"); res=[]; t=threading.Thread(target=lambda: res.append(http("/say",{"customer":W,"message":"Cancel our order!","message_id":"d2"}))); t.start(); t.join(45); c.execute("ROLLBACK")
    time.sleep(.5); saved=len(chats.everything(W))
    check("B7b","Another program locks the database for longer than 30 s","message saved later, or sender told it was not",f"answer={res} really_saved={saved}",saved or not res or '"saved": true' not in res[0])
def b7c():
    o=order_for(W); real=orders._at_factory; orders._at_factory=lambda *a:(_ for _ in ()).throw(sqlite3.OperationalError("disk full"))
    try: approve(o)
    finally: orders._at_factory=real
    st=ST(o); drain(); check("B7c","Factory accepted, then our database fails before we write it down","after recovery: placed, one factory order",f"state={st}->{ST(o)} factory_orders={list(factory())} calls={len(SPY)}",ST(o)=="placed" and len(factory())==1)
def b8():
    o=approved_unsent(); ai(**CANCEL("cancel our order"),writer=RuntimeError("down"),form=RuntimeError("down")); say(W,"cancel our order"); back()
    check("B8","Form and writer AIs fail after the cancel was understood","cancel already applied",f"submits={len(SPY)} cancel={'cancel_request' in kinds()}",not SPY and "cancel_request" in kinds())
S=[b1,b2,b2b,b3,b3b,b4,b4b,b5,b5b,bad("B6a","plain text","I think they want to cancel."),bad("B6b","cut-off JSON",'{"intents": [{"intent": "cancel_or'),bad("B6c","empty list",'{"intents": []}'),bad("B6d","all fields wrong",'{"intents":[{"intent":"kill","confidence":"high"}]}'),b7,b7c,b8,b7b]
for f in S: scenario(f)
finish("s_b")
