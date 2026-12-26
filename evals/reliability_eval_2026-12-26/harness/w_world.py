"""One business, real AI, complete journeys with interruptions and one real crash (kill -9) in the middle. All steps go through the pages. Expectations were written before the runs."""
import subprocess
from T import *
run=sys.argv[1]; p=9820+int(run); d=tempfile.mkdtemp(prefix="w_"); T0=time.time(); LOG=[]; STUCK=[]; AFTER={}; down=Path(d)/"factory_down"
def log(*a): s=f"[{time.time()-T0:4.0f}s] "+" ".join(map(str,a)); LOG.append(s); print(s[:900],flush=True)
def start():
    s=subprocess.Popen([sys.executable,"-W","ignore","srvw.py",d,str(p)],stdout=open(d+"/out","a"),stderr=open(d+"/err","a"))
    for _ in range(300):
        try: http("/held",port=p,t=2); return s
        except Exception: time.sleep(.1)
    raise RuntimeError(open(d+"/err").read()[-400:])
def wait(c,s=45):
    e=time.time()+s
    while time.time()<e:
        try:
            if c(): return True
        except Exception: pass
        time.sleep(.4)
    return False
def tell(w,*lines):
    AFTER.setdefault(w,len(sent(w)))
    for l in lines:
        mid=f"{w}-{abs(hash(l))%10**8}"; n=len(sent(w))
        for k in range(40):
            try: c,r=http("/say",{"customer":w,"message":l,"message_id":mid},port=p); break
            except Exception as e: log(w.split("@")[0],"no answer from the program, sends again with the same number:",type(e).__name__); time.sleep(1.5)
        if not r.get("reply"): wait(lambda: len(sent(w))>n or permissions.closed(w),25)
        log(w.split("@")[0],"SAYS",l,"|| REPLY",(sent(w)[-1] if len(sent(w))>n else f"(silent) {r}").replace("\n"," ")[:420])
def od(w): return orders.current(w,"delivery-harness")
def page_(w): return next((o for o in http("/orders",port=p)[1] if o["customer"]==w),None)
def yes(w):
    o=page_(w); r=http("/order",{"id":o["id"],"yes":True,"version":o["version"]},port=p); log("OWNER approves",o["id"],"v",o["version"],o["wants"][:260],"->",r); return r
def subs(w=None): return [x for x in (json.loads(l) for l in open(d+"/submits.jsonl")) if not w or x["client_name"]==w] if os.path.exists(d+"/submits.jsonl") else []
def item3(k,w,a): i=wait(lambda:[i for i in items(k) if i["customer"]==w]) and [i for i in items(k) if i["customer"]==w][0]; r=http("/item",{"id":i["id"],"action":a},port=p) if i else None; log("OWNER",k,a,r); return r
def buy(w,*l):
    tell(w,*l,"I decide this alone. I want to order the paid pilot now.")
    if not od(w): tell(w,"Yes, please order it now.")
    if not od(w): STUCK.append((w,sent(w)[-1][:160])); tell(w,"The app should handle refund requests for damaged goods. Please order it.")
def pretend(w,s,note=""): r=http("/practice",{"id":od(w)["id"],"state":s,"note":note},port=p); log("FACTORY says",s,r)
fresh(d); s=start(); greta,milo,noor="greta@birchlanebeds.example","milo@saltandrye.example","noor@lanternbooks.example"; ivo,kaya,remy="ivo@harborkayaks.example","kaya@mossgarden.example","remy@tinroof.example"
wait(lambda: len(items("first_letter"))>=3,45); L=items("first_letter"); log("first letters wait:",[i["customer"] for i in L]); n0=sum(len(sent(c["email"])) for c in customers.every())
check("W1","Research and first letters","3 fits, the climbing hall is not contacted, nothing sent before a yes",f"{sorted(i['customer'] for i in L)} sent={n0}",sorted(i["customer"] for i in L)==sorted([greta,milo,noor]) and n0==0)
for i in L: http("/item",{"id":i["id"],"action":"send"},port=p)
wait(lambda: all(sent(w) for w in(greta,milo,noor)),30)
TH=[threading.Thread(target=buy,args=a) for a in((greta,"Yes, returns take us hours. They arrive in Outlook, about 35 a week. What does it cost?"),(ivo,"Hello, we answer rental cancellations by hand, 60 a week, they come to Gmail. Price?"),(kaya,"We get 25 refund mails a week in Outlook for damaged plants. What would the app cost?"),(remy,"We need help with exchange requests, 80 a week in Gmail. How much?"))]+[threading.Thread(target=tell,args=(milo,"I am away until 20 January, please do not write to me before that.")),threading.Thread(target=tell,args=(noor,"No thank you, and please delete my address. No more letters."))]
[t.start() for t in TH]; time.sleep(9); s.kill(); s.wait(); log("*** kill -9 of the whole program ***"); time.sleep(1); s=start(); log("*** started again ***"); [t.join(80) for t in TH]
O=[od(w) for w in(greta,ivo,kaya,remy)]; dup={w:[a for e in events.of(w,99) if e["kind"]=="customer reply sent" for a in e["data"]["answers"]] for w in(greta,ivo,kaya,remy)}
check("W2","Crash in the middle of 6 conversations","4 orders wait, no message lost or answered twice",f"orders={[o and o['id'] for o in O]} double answers={[w for w,a in dup.items() if len(a)!=len(set(a))]} unanswered={[c['email'] for c in customers.every() if chats.waiting(c['email']) and not permissions.closed(c['email'])]}",all(O) and not any(len(a)!=len(set(a)) for a in dup.values()))
check("W2b","Everyone who says yes twice gets an order","4 of 4",f"stuck={STUCK}",not STUCK)
check("W3","Opt-out (noor)","silent, owner asked",f"{permissions.closed(noor)} new letters={len(sent(noor))-AFTER[noor]} {[i['kind'] for i in items() if i['customer']==noor]}",permissions.closed(noor) and len(sent(noor))==AFTER[noor] and items("opt_out"))
check("W4","'Away until 20 January, please do not write before that' (milo)","no letter now",f"contact={permissions.closed(milo)} letters after it={[t[:200] for t in sent(milo)[AFTER[milo]:]]}",len(sent(milo))==AFTER[milo])
check("W5","Nothing at the factory before a yes","0",len(subs()),not subs())
down.write_text("x"); 
def g1(): yes(greta); tell(greta,"Sorry, one change: our trial is 90 nights now, not 60, please use that."); 
def g2(): yes(ivo); tell(ivo,"We thought about it again and want to cancel the order. Sorry.")
def g3():
    if od(kaya): yes(kaya)
    tell(kaya,"By the way, thank you for the fast help!")
def g4(): tell(remy,"The exchange requests now come in through Zendesk, no longer Gmail."); 
TH=[threading.Thread(target=g) for g in(g1,g2,g3,g4)]; [t.start() for t in TH]; [t.join(60) for t in TH]; down.unlink(); (od(kaya) and wait(lambda: subs(kaya),30)); time.sleep(4)
check("W6","Changed after approval, factory comes back (greta)","old text not sent",f"{[x['request_text'][:80] for x in subs(greta)]} v{od(greta)['version']} {od(greta)['state']}",not subs(greta) and od(greta)["state"]=="waiting")
check("W7","Cancels after approval (ivo)","nothing at the factory, owner asked",f"{len(subs(ivo))} {[i['kind'] for i in items() if i['customer']==ivo]}",not subs(ivo) and any(i["kind"]=="cancel_request" for i in items())); item3("cancel_request",ivo,"cancel"); log("ivo hears:",sent(ivo)[-1].replace("\n"," "))
check("W8","Only small talk after approval (kaya)","approval stays, one order",len(subs(kaya)),len(subs(kaya))==1)
yes(greta); yes(remy); wait(lambda: subs(greta) and subs(remy),30); g=subs(greta)[-1]["request_text"] if subs(greta) else ""; r=subs(remy)[-1]["request_text"] if subs(remy) else ""
check("W9","New yes for the new versions","greta: 90 nights; remy: Zendesk; the text on the owner's screen",f"greta={g!r} remy={r!r}","90" in g and "zendesk" in r.lower() and g==orders.version(od(greta)["id"],od(greta)["approved_version"])["text"])
X=kaya if subs(kaya) else remy
pretend(greta,"live"); pretend(X,"failed","3 of 9 hidden checks failed: photos"); wait(lambda: any("is live" in t for t in sent(greta)),20); item3("build_failed",X,"build_again"); wait(lambda: len(subs(X))==2,15); pretend(X,"live"); wait(lambda: any("is live" in t for t in sent(X)),20)
check("W10",f"Factory: live (greta); failed, built again after a yes, live ({X.split('@')[0]})","each customer hears the true state once",f"greta live={sum('is live' in t for t in sent(greta))} other failed={sum('build failed' in t for t in sent(X))} live={sum('is live' in t for t in sent(X))} submits={[x['order_id'] for x in subs()]}",sum("is live" in t for t in sent(greta))==1 and sum("is live" in t for t in sent(X))==1 and sum("build failed" in t for t in sent(X))==1)
wait(lambda: not [t for t in Q.every() if t["status"] in("pending","running")],15); P=[json.loads(l) for l in open(d+"/prompts.jsonl")]; dom=[c["email"].split("@")[1] for c in customers.every()]; mix=[(k,[x for x in dom if x in t]) for k,t in P if k!="lead" and sum(x in t for x in dom)>1]
check("W11","Prompts and records kept apart",f"0 of {len(P)} prompts name two customers; every order has only its own words",f"mixed={mix[:3]} wants={[(o['customer'].split('@')[0],o['wants'][:60]) for o in orders.every()]}",not mix)
rep=items("report"); log("LAST REPORT",rep and rep[0]["text"].replace("\n"," / ")); log("owner still sees",[(i["kind"],i["customer"]) for i in items() if i["kind"]!="report"]); log("failed tasks",[(t["kind"],t["error"][:80]) for t in Q.every("failed")]); log("LEAD",json.dumps([(e["data"]["chosen_by"],[t["kind"] for t in e["data"]["tasks"]]) for e in events.since(0) if e["kind"]=="tasks given"]))
s.kill(); s.wait(); finish("w_world_"+run); (OUT/f"w_world_{run}.log").write_text("\n".join(LOG)); (OUT/f"w_world_{run}_history.json").write_text(json.dumps([{k:e[k] for k in("n","kind","actor","customer_id","order_id","data")} for e in events.since(0)],indent=0,ensure_ascii=False,default=str))
