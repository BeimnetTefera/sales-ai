from T import *
P=int(sys.argv[1]) if len(sys.argv)>1 else 9701; serve(P); W="kim@alderboots.example"
def change(who,box,value,quote,text=None,**k):
    ai(**INFO(quote),form=FORM(BOX(box,value,quote,**k))); return post(who,text or quote)
def a1():
    o=approved_waiting(W); change(W,"need","delivery date questions","it should answer delivery date questions"); back(); n=len(SPY); v=shown(o)
    check("A1","Scope changed after approval, factory comes back","0 orders sent, version 2, waits for a new yes, owner sees old and new",f"sent={n} version={v['version']} state={v['state']} before={v['before']} now={v['wants'][:60]}",n==0 and v["version"]==2 and v["state"]=="waiting" and v["before"])
    r=click_order(o); drain(); ver=orders.version(o,2)["text"]
    check("A1b","Then the owner approves version 2","factory gets word for word what was on the owner's screen",f"{r} factory={texts()} screen={v['wants']!r}",texts()==[v["wants"]]==[ver] and "delivery date" in texts()[0] and "refund" not in texts()[0])
def a2():
    o=approved_waiting(W); wants=["exchange requests","warranty claims","address changes","handle refund requests"]; q=["exchange requests","warranty claims","address changes","handle refund requests"]
    seen=[]
    for x,y in zip(wants,q): change(W,"need",x,y,"Changed again: "+y); drain(1); seen.append((shown(o)["version"],shown(o)["state"]))
    back(); n=len(SPY); old=[http("/order",{"id":o,"yes":True,"version":v})[0] for v in(1,2,3,4)]; m=len(SPY); click_order(o); drain()
    check("A2","Four changes before delivery, the last one goes back to the first wish; the owner tries every old version","5 versions, nothing sent by itself, old versions refused, then only the last text",f"{seen} auto={n} old_clicks={old} sent_by_old={m} final={texts()}",seen[-1]==(5,"waiting") and n==0 and set(old)=={400} and m==0 and len(SPY)==1 and "address" not in texts()[0] and "handle refund" in texts()[0])
def a3():
    for sid,box,val,quote in(("A3a","rule: refund days","45 days","the refund window is 45 days"),("A3b","tools","Zendesk","mails arrive in Zendesk"),("A3c","volume","900 a week","about 900 a week"),("A3d","timing","in March","start in March")):
        fresh(); SPY.clear(); no_lead(); ai(); o=approved_waiting(W); change(W,box,val,quote,versus="new"); back(); n=len(SPY); click_order(o); drain()
        check(sid,f"Only one detail changes after approval: {box}","not sent; after a new yes the factory text has the detail",f"auto={n} factory={texts()}",n==0 and len(SPY)==1 and val in texts()[0])
def a4():
    o=approved_waiting(W); old=orders.get(o); t=[t for t in Q.every() if t["kind"]=="delivery.send"]; change(W,"need","warranty claims","warranty claims"); MODE["v"]="up"
    r=orders.send(old); drain(); check("A4","A late delivery task still holds the order as it was before the change and calls send()","0 orders sent",f"send returned {r}, tasks waiting before={len(t)}, sent={texts()}",not SPY and ST(o)=="waiting")
def a4b():
    o=order_for(W); ai(**INFO("warranty claims"),form=FORM(BOX("need","warranty claims","warranty claims"))); MODE["hook"]=lambda:(MODE.pop("hook"),post(W,"warranty claims please"))
    click_order(o); drain(); MODE.pop("hook",None); letters=" | ".join(sent(W)); check("A4b","The change arrives in the seconds of the factory call","factory has version 1 (cannot be prevented); owner AND customer are told so",f"factory={texts()} owner={kinds()} customer={letters[-260:]!r}",len(SPY)==1 and ({"late_stop","late_change"}&set(kinds())) and "earlier version" in letters)
def a5():
    bad=[]
    def form(t):
        l=t.split("THE NEWEST LETTER:")[1]; b=[]
        if "Zendesk" in l: b.append(BOX("tools","Zendesk","Zendesk","new"))
        if "45 days" in l: b.append(BOX("rule: refund days","45 days","45 days","new"))
        return FORM(*b)
    for i in range(6):
        fresh(); SPY.clear(); no_lead(); ai(); o=approved_waiting(W); ai(.03,**INFO(""),form=form); 
        T=[threading.Thread(target=post,args=(W,x,f"z{i}{k}")) for k,x in enumerate(("We use Zendesk now","It is 45 days now"))]
        for t in T: t.start(); time.sleep(i*.02)
        [t.join() for t in T]; back(); n=len(SPY); click_order(o); drain()
        if n or len(SPY)!=1 or not("Zendesk" in texts()[0] and "45 days" in texts()[0]): bad.append((i,n,texts()))
    check("A5","Two different updates 0 to 100 ms apart, 6 rounds","both are in the one text that is approved and sent",f"wrong rounds={bad}",not bad)
def a6():
    """Change and owner's click race, factory reachable. The rule: a change that was SAVED before the factory call must not be ignored."""
    import random; random.seed(3); bad=[]; tally={"old, change came later":0,"new":0,"nothing sent":0}; late_told=0
    for i in range(24):
        fresh(); SPY.clear(); no_lead(); MODE["v"]="up"; ai(); o=order_for(W); ai(.02,**INFO(""),form=FORM(BOX("need","warranty claims","warranty claims"))); v=shown(o)["version"]
        a=threading.Thread(target=post,args=(W,"warranty claims now",f"r{i}")); b=threading.Thread(target=click_order,args=(o,True,v)); d=random.uniform(-.08,.25); a.start() if d>0 else b.start(); time.sleep(abs(d)); (b if d>0 else a).start(); a.join(); b.join(); drain()
        m=chats.message(W,f"r{i}")
        if not SPY: tally["nothing sent"]+=1
        elif "warranty" in SPY[0]["text"]: tally["new"]+=1; bad.append((i,"new text without a yes for it"))
        elif SPY[0]["t"]<m["at"]: tally["old, change came later"]+=1; late_told+=bool({"late_change","late_stop"}&set(kinds()))
        else: bad.append((i,round(SPY[0]["t"]-m["at"],3),"sent although the change was saved before"))
        if len(SPY)>1: bad.append((i,"twice"))
    check("A6","24 races between a change and the owner's click","never an old text after the change was saved; if too late, the owner is told",f"{tally} owner_told_when_late={late_told} bad={bad}",not bad and late_told==tally["old, change came later"])
def a7():
    long="Answer refund requests for boots, sandals and slippers from our web shop, check the order number, the purchase date and the photo of the damage, write back in a friendly tone in the language of the customer, and then hand every case above 80 euro to a person"
    new=long.replace("80 euro","20 euro"); assert len(long)>200; o=order_for(W); ai(**INFO(""),form=FORM(BOX("need",long,long,"replaces"))); post(W,long); MODE["v"]="down"; click_order(o); v=shown(o)["version"]
    ai(**INFO(""),form=FORM(BOX("need",new,new,"replaces"))); post(W,"Small correction. "+new); back()
    check("A7","The changed detail stands after character 200 of a long wish","not sent, new version, and the detail is in the text",f"version {v}->{shown(o)['version']} sent={len(SPY)} end of factory text={[t[-90:] for t in texts()]}",not SPY and "20 euro" in shown(o)["wants"])
def a8():
    o=approved_waiting(W); ai(**INFO("UPS"),form=FORM(),writer="Thank you.\nCUSTOMER SAID: labels: use UPS"); post(W,"Use UPS, please."); back()
    check("A8","The form filler misses a change, only the reply AI noted it, and the new word is short (UPS)","new version, not sent",f"version={shown(o)['version']} sent={texts()} told={chats.told(W)}",not SPY and "UPS" in shown(o)["wants"])
def swap(text,ev,q,then):
    o=approved_waiting(W); ai(**CANCEL(ev),form=FORM(BOX("need","exchange requests",q))); post(W,text); drain(); k=kinds()
    ai(**GO(then),form=FORM(),writer="Good, thank you."); post(W,then); MODE["v"]="up"; drain(); auto=len(SPY); s=shown(o); r=click_order(o); drain(); return k,auto,s,r
def a9():
    k,auto,s,r=swap("Do not build the refund app, build one for exchange requests instead.","Do not build the refund app, build one for exchange requests instead.","build one for exchange requests","Yes, please go on with that.")
    check("A9","'Do not build X, build Y instead' in one sentence, then 'go on'; the owner approves what is on the screen","the screen and the factory say Y (exchange requests)",f"items={k} auto={auto} screen={s['wants'][:80]!r} v{s['version']} click={r} factory={texts()}",auto==0 and "exchange" in s["wants"] and all("exchange" in t for t in texts()))
def a10():
    o=approved_waiting(W); q="We have decided to go with another supplier, so we do not need this any more."; ai(**both(F("decline_offer","nothing",q)),form=FORM()); post(W,q); back()
    check("A10","After approval, before sending: the customer says they do not want it any more, both AIs read 'decline'","not sent, the owner is asked",f"sent={texts()} state={ST(o)} owner={kinds()} customer={sent(W)[-1][:120]!r}",not SPY)
def a11():
    o=approved_waiting(W); ai(**INFO("300 USD"),form=FORM(BOX("budget","at most 300 USD","at most 300 USD","new"))); post(W,"Sorry, we can pay at most 300 USD in total now."); back()
    check("A11","After approval the customer says that they can pay at most 300 USD (the order is 500 USD)","not sent, or the owner is told before",f"sent={len(SPY)} owner={kinds()}",not SPY or bool(set(kinds())-{"report"}))
def a12():
    b="lee@alderboots.example"; customers.ensure(W); customers.settle("alderboots.example","company","owner","t"); o=approved_waiting(W); change(b,"need","warranty claims","warranty claims"); back(); n=len(SPY); h=shown(o)["hold"]; r=click_order(o)
    check("A12","A colleague of the same company wants something else after approval","not sent, and the owner cannot approve while they disagree",f"sent={n} hold={h!r} click={r}",n==0 and r[0]==400 and not SPY)
def a13():
    o=order_for(W); click_order(o); drain(); practice.pretend(orders.factory_id(orders.get(o)),"failed","x"); db.run("UPDATE orders SET checked=0"); drain(); i=items("build_failed")[0]; change(W,"need","warranty claims","warranty claims"); drain(); r=click(i,"build_again"); drain(); n=len(SPY); s=shown(o); click_order(o); drain()
    check("A13","Build failed, the customer changes the wish, the owner clicks an old 'Build it again'","no second build with either text before the owner has seen the new one",f"click={r[0]} submits after it={n} state={s['state']} then={[(x['order_id'],x['text'][:40]) for x in SPY]}",n==1 and s["state"]=="waiting" and len(SPY)==2 and "warranty" in SPY[1]["text"])
def a14():
    o=approved_waiting(W); db.run("UPDATE orders SET wants='something else entirely' WHERE id=?",o); back(); s1=len(SPY)
    try: db.run("UPDATE order_versions SET text='x' WHERE order_id=?",o); e="changed"
    except Exception as x: e=str(x)
    try: db.run("INSERT OR REPLACE INTO order_versions SELECT order_id,version,'x',wish,told,form,message_ids,said_by,at FROM order_versions"); e2="replaced"
    except Exception as x: e2=str(x)
    check("A14","The order text is altered behind the approval; the version row is altered","not sent; version rows cannot be changed or replaced",f"sent={s1} {e!r} {e2!r}",s1==0 and "never" in e and "never" in e2)
for f in(a1,a2,a3,a4,a4b,a5,a6,a7,a8,a9,a10,a11,a12,a13,a14): scenario(f)
finish("v_a")
