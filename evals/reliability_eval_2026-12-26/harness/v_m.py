from P3 import *
import random
part=sys.argv[1]
def cust(k): return f"user{k:02d}@shop{k:02d}.example"
if part=="many":   # 12 customers at once: each orders, changes the wish twice, the owner approves in between
    d=newdir(); fresh(d); no_lead(); ai(); N=12
    for k in range(N): order_for(cust(k),f"refunds CANARY{k:02d}")
    s=start(d,9751,.05); from concurrent.futures import ThreadPoolExecutor
    def life(k):
        w,o=cust(k),f"P{k+1}"; psay(9751,w,f"Change: we need exchanges CANARY{k:02d}",f"{k}a"); v=[x for x in http("/orders",port=9751)[1] if x["id"]==o][0]["version"]; T=threading.Thread(target=psay,args=(9751,w,f"Change: we need warranty CANARY{k:02d}",f"{k}b")); T.start(); time.sleep(random.random()*.1); r=http("/order",{"id":o,"yes":True,"version":v},port=9751); T.join(); return r[0]
    with ThreadPoolExecutor(N) as ex: r=list(ex.map(life,range(N)))
    idle(d); mid=subs(d); left=[o for o in orders.every() if o["state"]=="waiting"]; [http("/order",{"id":o["id"],"yes":True,"version":o["version"]},port=9751) for o in left]; idle(d); S=subs(d); kill(s); calls=[json.loads(l) for l in open(d+"/calls.jsonl")]
    bad=[]; 
    for k in range(N):
        mine=[x for x in S if x["client_name"]==cust(k)]; m=chats.message(cust(k),f"{k}b"); 
        if len(mine)!=1 or set(re.findall(r"CANARY\d\d",mine[0]["request_text"]))!={f"CANARY{k:02d}"}: bad.append((k,"count or mixed",[x["request_text"] for x in mine])); continue
        t=mine[0]["request_text"]; yes=[e["data"].get("version") for e in events.of(cust(k),99) if e["kind"]=="order approved"]; 
        if t not in [orders.version(f"P{k+1}",v)["text"] for v in yes]: bad.append((k,"text nobody approved"))
        if "warranty" not in t and orders.get(f"P{k+1}")["handed_at"]>m["at"]: bad.append((k,"old text after the change was saved"))
        if set(re.findall(r"CANARY\d\d",json.dumps(chats.everything(cust(k)))+json.dumps(companies.get(cust(k)))))!={f"CANARY{k:02d}"}: bad.append((k,"other customer's words"))
    mix=[c for c in calls if len(c[1])>1]; check("M1","12 customers at once: change, change again, and the owner approves in between","one order each, own words only, a text the owner approved, newest unless too late",f"first clicks={sorted(r)} sent at once={len(mid)} after second yes={len(S)} bad={bad} mixed prompts={len(mix)} of {len(calls)}",not bad and not mix and len(S)==N)
if part=="kill":   # kill -9 at random moments while a change and an approval are running
    random.seed(11); out=[]; bad=[]
    def trial(i):
        import subprocess; d=newdir(); return i,d
    for i in range(10):
        d=newdir(); fresh(d); no_lead(); ai(); w=cust(1); order_for(w,"refunds CANARY01"); p=9760+i; s=start(d,p,.04); T=[threading.Thread(target=psay,args=(p,w,"Change: we need warranty CANARY01","k1")),threading.Thread(target=lambda: _q(p))]
        def _q(p):
            try: http("/order",{"id":"P1","yes":True,"version":1},port=p)
            except Exception: pass
        [t.start() for t in T]; time.sleep(random.uniform(.0,.45)); kill(s); [t.join() for t in T]; fresh(d); m=chats.message(w,"k1"); had=[x["request_text"][:12] for x in subs(d)]; s=start(d,p,.02); psay(p,w,"Change: we need warranty CANARY01","k1"); idle(d); o=orders.get("P1"); m=chats.message(w,"k1"); S=subs(d); 
        if o["state"]=="waiting": http("/order",{"id":"P1","yes":True,"version":o["version"]},port=p); idle(d)
        kill(s); fresh(d); S=subs(d); o=orders.get("P1"); F_=json.loads(open(d+"/factory.json").read()); n=copies(w,"Change: we need warranty CANARY01"); reps=[a for e in events.of(w,99) if e["kind"]=="customer reply sent" for a in e["data"]["answers"]]
        old=[x for x in S if "warranty" not in x["request_text"]]; told=bool({"late_change","late_stop"}&{x["kind"] for x in items()})
        ok=len(F_)==1 and n==1 and reps==["k1"] and (not old or told); out.append((i,"old, owner told" if old else "new",len(S),reps)); 
        if not ok: bad.append((i,len(F_),n,reps,had,[x["request_text"][:12] for x in S],[x["kind"] for x in items()],o["state"]))
    check("M2","kill -9 at 10 random moments while a change and the owner's yes run, then restart and the customer sends again","one factory order, message once, one reply; an old text only if the owner is told that it was too late",f"{out} bad={bad}",not bad)
if part=="misc":
    serve(9752)
    def m3():
        w="a@x.example"; o=approved_waiting(w); k=[]; ai(**INFO(""),form=FORM(BOX("need","warranty claims","warranty claims"))); post(w,"we need warranty claims"); ai(**CANCEL("Please cancel our order."),form=FORM()); post(w,"Please cancel our order."); MODE["v"]="up"; drain(); click(items("cancel_request")[0],"cancel"); http("/item",{"id":1,"action":"seen"}); ev=[(e["name"] or e["kind"],e["actor"],{x:e["data"].get(x) for x in("version","before","message_ids","message","quote","why") if e["data"].get(x)}) for e in events.of(w,99)]; names=[e[0] for e in ev]
        need=["OWNER_APPROVAL_GRANTED","CUSTOMER_MESSAGE_RECEIVED","REQUIREMENT_CHANGED","FACTORY_SUBMISSION_BLOCKED","ORDER_CANCEL_REQUESTED","ORDER_CANCELLED"]; Path("../results/history_example.json").write_text(json.dumps(ev,indent=1,ensure_ascii=False,default=str)); v=orders.versions(o)
        check("M3","Can the history alone explain: ordered, approved, changed, approval ended, cancelled?","all steps, in order, with who, which version and which message; both texts kept",f"{names} versions={[x['text'][:22] for x in v]}",all(n in names for n in need) and [names.index(n) for n in need]==sorted(names.index(n) for n in need) and len(v)==2)
    def m4():
        w="a@x.example"; o=order_for(w); MODE["v"]="down"; click_order(o); a=[e["kind"] for e in events.of(w,99)]; r=click_order(o); MODE["v"]="up"; drain(); t=db.run; 
        try: db.run("INSERT OR REPLACE INTO events SELECT n,at,'x',actor,customer_id,task_id,data,name,order_id FROM events LIMIT 1"); e="replaced"
        except Exception as x: e=str(x)
        check("M4","History: a failed call to the factory, and a history row overwritten with REPLACE","the failed call is in the history; the overwrite is refused",f"after the failed call={a}; overwrite: {e}",any("factory" in x or "retry" in x or "again" in x for x in a) and "never" in e)
    def m5():
        w="a@x.example"; ai(**both(F("buy","order","I want it")),form=FORM(BOX("need","refunds","refunds","new"),BOX("approver","me","only me decide","new")),writer="Fine.\nPLACE ORDER: refunds app"); chats.add(w,{"id":"p","from":"sales","text":"The price is 500 USD."}); 
        for _ in range(3): post(w,"I want it. refunds. only me decide",f"b{_}")
        post(w,"I want it. refunds. only me decide","b0"); drain(); check("M5","The same yes in three messages and one repeated number","one order",f"orders={[(x['id'],x['state']) for x in orders.every()]}",len(orders.every())==1)
    for f in(m3,m4,m5): scenario(f)
finish("v_m_"+part)
