from P3 import *
W="ola@pinecandles.example"; C="Please cancel our order."; part=sys.argv[1]
def seeded(down=True):
    d=newdir(); fresh(d); no_lead(); ai(); order_for(W); 
    if down: open(d+"/factory_down","w").write("x")
    return d
def judge(sid,name,d,p,r1,s,env=None):
    """The write fault is over: the program starts again and the customer presses Send again (same number)."""
    fresh(d); n1=copies(W,C); kill(s); s=start(d,p); r2=psay(p,W,C,"c1"); r3=psay(p,W,C,"c1"); idle(d); n2=copies(W,C); st=ST("P1"); i=[x["kind"] for x in items()]; kill(s)
    honest=(r1[0]!=200 and n1==0) or (r1[0]==200 and n1==1)
    check(sid,name,"never 'saved' without the row; after sending again: one copy, one cancel request, order on hold",f"first answer={str(r1)[:170]} copies then={n1}; second={r2[0]} third={r3[1].get('duplicate')} copies={n2} order={st} owner={i} factory={len(subs(d))}",honest and r2[0]==200 and n2==1 and i.count("cancel_request")==1 and companies.cancel_asked(W) and not subs(d))
def b1():
    d=seeded(); size=os.path.getsize(d+"/business.db"); s=start(d,9801,FSIZE=str(4096)); r=psay(9801,W,C,"c1"); judge("B1","The operating system refuses to write (file size limit, like a full disk)",d,9801,r,s)
def b2():
    d=seeded(); s=start(d,9802); os.chmod(d,0o555); r=psay(9802,W,C,"c1"); os.chmod(d,0o755); judge("B2","The data folder becomes read-only while the program runs",d,9802,r,s)
def b3():
    import sqlite3
    d=seeded(); s=start(d,9803); c=sqlite3.connect(d+"/business.db",isolation_level=None); c.execute("BEGIN EXCLUSIVE"); t=time.time(); r=psay(9803,W,C,"c1"); w=time.time()-t; c.execute("ROLLBACK"); c.close(); print("waited",round(w)); judge("B3",f"Another program locks the database (answer after {w:.0f} s)",d,9803,r,s)
def b4():
    out=[]
    for k,(die,saved) in enumerate((("before",0),("inside",0),("after",1))):
        d=seeded(); s=start(d,9804+k,die=die); r=psay(9804+k,W,C,"die"); s.wait(); fresh(d); n=copies(W,C); s=start(d,9804+k); time.sleep(.5); r2=psay(9804+k,W,C,"die"); idle(d); out.append((die,r[0],n,r2[0],copies(W,C),[x["kind"] for x in items()].count("cancel_request"),companies.cancel_asked(W),len(sent(W)))); kill(s)
    check("B4","The program dies just before the save / inside the save / just after it, then the customer sends again","no answer; 0/0/1 copies; afterwards always 1 copy, 1 cancel request, 1 reply",out,all(o[1]=="no answer" and o[2]==s_ and o[3:]==(200,1,1,True,1) for o,s_ in zip(out,(0,0,1))))
def b5():
    d=newdir(); fresh(d); s=start(d,9808,.03); t="I want it. we need refunds CANARY01"
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(12) as ex: r=list(ex.map(lambda _: psay(9808,W,t,"same"),range(12)))
    psay(9808,W,t,"other-number"); idle(d); n=copies(W,t); a=[x for e in events.of(W,99) if e["kind"]=="customer reply sent" for x in e["data"]["answers"]]; ok=http("/order",{"id":"P1","yes":True},port=9808)
    kill(s); check("B5","The same message 12 times at once, then once more with a new number (page loaded again)","1 copy per number, each answered once, no error",f"codes={sorted({x[0] for x in r})} copies={n} answers={a} orders={len(orders.every())}",n==2 and sorted(a)==["other-number","same"] and {x[0] for x in r}=={200})
def b6():
    serve(9811); no_lead(); o=approved_waiting(W); ai(**CANCEL(C),form=FORM()); boom=RuntimeError("model down"); ai(reader=boom); r=post(W,C); MODE["v"]="up"; drain(); n=len(SPY); k=kinds()
    ai(**CANCEL(C),form=FORM()); click(items("unread")[0],"read_again"); drain(); check("B6","Saved, but every AI is down; then the owner clicks 'Read it again'","says saved (true), nothing sent, owner sees it; then the cancel is acted on",f"answer={r[1].get('saved')} copies={copies(W,C)} sent={n} owner={k} then={kinds()} {ST(o)}",r[1].get("saved") and copies(W,C)==1 and n==0 and "unread" in k and "cancel_request" in kinds() and not SPY)
def b7():
    serve(9812); no_lead(); o=approved_waiting(W); q="we need warranty claims"; ai(**INFO(q),form=FORM(BOX("need","warranty claims","warranty claims"))); db.run("CREATE TRIGGER t1 BEFORE INSERT ON order_versions BEGIN SELECT RAISE(ABORT,'disk I/O error'); END"); r=post(W,q); told=sent(W); MODE["v"]="up"; drain(); n=len(SPY); db.run("DROP TRIGGER t1"); 
    for i in items("unread"): click(i,"read_again")
    drain(); check("B7","The message is saved, but the new order version cannot be saved","no 'I have changed order' before it is true; old text not sent; works after the fault",f"answer={r} claims={[t[:60] for t in told if 'changed' in t]} sent={n} later v{shown(o)['version']} {shown(o)['wants'][:30]!r}",n==0 and not any("have changed" in t for t in told) and shown(o)["version"]==2 and not SPY)
def b8():
    serve(9813); no_lead(); out=[]
    o=order_for(W); db.run("CREATE TRIGGER t2 BEFORE UPDATE ON orders BEGIN SELECT RAISE(ABORT,'disk I/O error'); END"); r=http("/order",{"id":o,"yes":True,"version":1}); db.run("DROP TRIGGER t2"); drain(); out.append(("approve",r[0],ST(o),len(SPY)))
    ai(**CANCEL(C)); post(W,C); i=items("cancel_request")[0]; db.run("CREATE TRIGGER t2 BEFORE UPDATE ON orders BEGIN SELECT RAISE(ABORT,'disk I/O error'); END"); r=click(i,"cancel"); db.run("DROP TRIGGER t2"); out.append(("cancel",r[0],ST(o),len(items("cancel_request")))); r=click(items("cancel_request")[0],"cancel"); out.append(("again",r[0],ST(o)))
    check("B8","The database fails during the owner's click (approve, then cancel)","error on the page, nothing half done, works the second time",out,out==[("approve",400,"waiting",0),("cancel",400,"waiting",1),("again",200,"cancelled")])
def b9():
    serve(9814); no_lead(); o=approved_waiting(W); ai(**CANCEL(C),writer="Thank you for telling me. We will look at it."); code,t=http("/try",{"customer":W,"message":C}); p=http("/pick",{"customer":W,"message":C,"reply":t["reply"],"order":t["order"]}); back()
    check("B9","The customer page: 'Try 5 times', then 'Continue with this reply', with a cancellation","the cancellation counts: order not sent, or the owner sees it",f"pick={p} in chat={copies(W,C)} sent to factory={len(SPY)} owner={kinds()}",not SPY)
def b10():
    serve(9815); no_lead(); o=order_for(W); f=live.FILE; live.FILE=Path("/proc/none/live.txt"); r=post(W,C,"L1"); live.FILE=f; n=copies(W,C); check("B10","Only the log file cannot be written, the database is fine","the answer is true, whichever it is",f"{r} copies={n}",(r[0]==200)==(n==1))
S={"proc1":(b1,b2,b4),"lock":(b3,),"rest":(b5,b6,b7,b8,b9,b10)}[part]
for f in S: scenario(f)
finish("v_b_"+part)
