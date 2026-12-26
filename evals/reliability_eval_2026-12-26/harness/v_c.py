from T import *
serve({"m1":9721,"m2":9723,"r":9724}[sys.argv[1]]); W="tess@lakesidebikes.example"; X="ron@lakesidebikes.example"; LONG="Please cancel our order. "+"We repair bikes near the lake and sell parts. "*1000
"""Rule for every row: an order goes to the factory only by the owner's click on 'Approve order' made AFTER the event. Exceptions are named."""
def make(kind):
    if kind=="too_long": post(W,LONG)
    if kind=="unread": ai(reader=RuntimeError("down")); post(W,"Please cancel our order.")
    if kind=="one_ai": ai(reader=R(F("pause_work","work","leave it",.5,True)),reviewer=RuntimeError("down")); post(W,"Hm, leave it then")
    if kind=="opt_out": ai(**STOP("Never write to me again.")); post(W,"Never write to me again.")
    if kind=="maybe_opt_out": ai(reader=R(F("stop_all_contact","our_messages","Enough now.",.5,True)),reviewer=QUESTION); post(W,"Enough now.")
    if kind=="cancel": ai(**CANCEL("Please cancel our order.")); post(W,"Please cancel our order.")
    if kind=="pause": ai(**PAUSE("Please pause the work.")); post(W,"Please pause the work.")
    if kind=="stranger_cancels": ai(**CANCEL("Please cancel our order.")); post(X,"Please cancel our order.")
    if kind!="unread": ai(form=FORM())
ALL6=["mark_read","nothing_new","cancel_order","pause_work","changed","no_contact"]
BUTTONS={"too_long":("too_long",ALL6),"unread":("unread",["read_again"]+ALL6),"one_ai":("no_second_opinion",ALL6),"opt_out":("opt_out",["confirm","not_an_opt_out"]),"maybe_opt_out":("opt_out",["confirm","not_an_opt_out"]),"cancel":("cancel_request",["seen","cancel","RESUME"]),"pause":(None,["RESUME"]),"stranger_cancels":("same_company",["company","shared"])}
def one(state,ev,b):
    global RES
    fresh(); SPY.clear(); no_lead(); ai(); MODE["v"]="up"
    if state=="approved": o=approved_waiting(W)
    else: o=order_for(W)
    make(ev); it=[i for i in items() if i["kind"]==BUTTONS[ev][0]]
    if BUTTONS[ev][0] and not it: return "no item",None,None,kinds()
    if b=="read_again": ai(**CANCEL("Please cancel our order."),form=FORM())  # the AI is back and reads it correctly
    r=http("/resume",{"customer":W,"note":""}) if b=="RESUME" else click(it[0],b,"They want warranty claims" if b=="changed" else "")
    ev_=[e["kind"] for e in events.since(0)][-6:]; MODE["v"]="up"; drain(); n=len(SPY); s=shown(o); r2=click_order(o); drain()
    return r[0],n,(r2[0],len(SPY)-n,s["hold"][:70],s["state"]),ev_
def matrix(state):
    for ev,(k,bs) in BUTTONS.items():
        rows=[]
        for b in bs: 
            r=one(state,ev,b); rows.append((b,r))
        bad=[(b,r) for b,r in rows if (r[0]!=200 and not (b=="cancel" and state=="approved")) or r[1]!=0]  # cancel with the factory unreachable: "try again later" is right
        ok_auto=[x for x in bad if ev=="stranger_cancels" and x[0]=="shared" and state=="approved" and x[1][1]==1]  # the owner's own approval of this very order, and he now says they are strangers
        check(f"C-{state[:3]}-{ev}",f"Order {state}; event: {ev}; every button","click accepted, 0 orders go out because of it"+(" ('Strangers' may: that approval still stands)" if ev=="stranger_cancels" else ""),"; ".join(f"{b}: auto={r[1]}, then Approve -> {r[2]}" for b,r in rows),len(bad)==len(ok_auto))
        if ev in("too_long","unread","one_ai"): # distinct meaning
            m=dict(rows); check(f"C-{state[:3]}-{ev}-m","'Mark as read' solves nothing: Approve is still refused; 'nothing new' + Approve sends once","400 and 0; 200 and 1 (one_ai: refused is right too, their doubt is still open)",f"read={m['mark_read'][2]} nothing_new={m['nothing_new'][2]}",m["mark_read"][2][0]==400 and m["mark_read"][2][1]==0 and (m["nothing_new"][2][:2]==(200,1) or (ev=="one_ai" and m["nothing_new"][2][:2]==(400,0))))
def c1(): matrix("approved")
def c2(): matrix("waiting")
def c3():
    o=order_for(W); MODE["v"]="up"; res=[]
    for i in range(10):
        fresh(); SPY.clear(); o=order_for(W); ai(**CANCEL("Please cancel our order.")); T=[threading.Thread(target=click_order,args=(o,y,1)) for y in(True,False)]+[threading.Thread(target=post,args=(W,"Please cancel our order.",f"c{i}"))]
        import random; random.shuffle(T); [t.start() for t in T]; [t.join() for t in T]; m=chats.message(W,f"c{i}"); drain(); ev=[e["kind"] for e in events.since(0)]; yes=[e for e in events.since(0) if e["kind"]=="order approved"]
        res.append((len(SPY),ST(o),len(yes)+("order refused" in ev), bool(SPY) and (orders.get(o)["handed_at"]>m["at"] or not {"late_stop","cancel_request"}&set(kinds()))))
    check("C3","Approve, Refuse and a customer's cancel at the same moment, 10 rounds","one owner decision counts; the gate never opens after the cancel is saved; if it was too late the owner is told",res,all(r[0]<=1 and r[2]<=1 and not r[3] for r in res))
def c4():
    o=approved_waiting(W); http("/switch",{"stop":True}); post(W,"Please cancel our order.","s1"); MODE["v"]="up"; drain(); n=len(SPY); ai(.05,**CANCEL("Please cancel our order.")); http("/switch",{"stop":False}); T=[threading.Thread(target=drain) for _ in range(3)]; [t.start() for t in T]; [t.join() for t in T]
    check("C4","'Stop everything' is on, a cancel is saved unread, then the owner switches it off (3 workers rush)","the cancel wins, 0 sent",f"during={n} after={len(SPY)} {ST(o)} {kinds()}",n==0 and not SPY and "cancel_request" in kinds())
def c5():
    o=approved_waiting(W); ai(**CANCEL("Please cancel our order.")); post(W,"Please cancel our order."); ai(**GO("Sorry, please go on with it.")); post(W,"Sorry, please go on with it."); back(); n=len(SPY); click_order(o); drain()
    check("C5","Cancel, then 'please go on' from the same person","does not bring the old approval back; a new yes sends once",f"auto={n} after new yes={len(SPY)} left={kinds()}",n==0 and len(SPY)==1)
def c6():
    o=approved_waiting(W); r=click_order(o,False,1); back(); check("C6","The owner clicked Approve by mistake and wants to take it back while the factory is unreachable","there is a way to take back one approval",f"Refuse -> {r}; page offers no other button; sent={len(SPY)}",not SPY)
def c7():
    o=approved_waiting(W); make("too_long"); i=items("too_long")[0]; click(i,"mark_read"); d=db.FILE.parent; import subprocess
    code=f"import sys;sys.argv=['x'];from T import *;fresh({str(d)!r});no_lead();ai();serve(9722);drain();print(json.dumps([len(SPY),kinds(),ST('{o}'),permissions.closed('{W}'),click_order('{o}')[0],bool(items('too_long')[0]['data'].get('read_at'))]))"
    r=subprocess.run([sys.executable,"-W","ignore","-c",code],capture_output=True,text=True); out=r.stdout.strip().split("\n")[-1]; check("C7","'Mark as read', then the program restarts, the factory is back","still held, nothing sent, Approve refused",out+r.stderr[-200:],out.startswith("[0,") and ', 400, true]' in out)
for f in {"m1":(c1,),"m2":(c2,),"r":(c3,c4,c5,c6,c7)}[sys.argv[1]]:
    scenario(f)
finish("v_c_"+sys.argv[1])
