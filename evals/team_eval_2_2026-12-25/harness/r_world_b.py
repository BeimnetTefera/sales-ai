"""One business, real AI, the app's own workers and heartbeat, eight journeys. Pauses are shortened (heartbeat 2 s, Lead rest 4 s), nothing else."""
from r_common import *
run=sys.argv[1]; T0=time.time(); D=fresh(); SPY.clear(); MODE["v"]="up"; real(); M.NUMBERS["heartbeat_seconds"]=2; Q.LEAD_REST=4; M.NUMBERS["factory_check_seconds"]=3; LOG=[]
def log(*a): s=f"[{time.time()-T0:4.0f}s] "+" ".join(str(x) for x in a); LOG.append(s); print(s,flush=True)
def wait(c,s=60):
    e=time.time()+s
    while time.time()<e:
        if c(): return True
        time.sleep(.5)
    return False
def talk(w,*lines):
    for l in lines:
        n=len(sent(w)); r=say(w,l); 
        if not r.get("reply") and not permissions.closed(w): wait(lambda: len(sent(w))>n,40)
        log(w.split("@")[0],"SAYS:",l,"|| REPLY:",(sent(w)[-1] if len(sent(w))>n else f"(silent) {r}").replace("\n"," ")[:420])
def oid(w): o=orders.current(w,"delivery-harness"); return o and o["id"]
def buy(w,first):
    talk(w,first,"I decide this alone. I want to order the paid pilot now.")
    for _ in range(2):
        if not oid(w): talk(w,"Yes, please order it now.")
M.start(); F_=["maya@fernandclay.example","jonas@nordlichtbikes.example","dina@oliverow.example","sam@tidepooltoys.example"]
wait(lambda: len(items("first_letter"))>=4 and len(research.more_to_find())==0 and not research.not_looked_at(),90); L=items("first_letter"); log("letters waiting:",[i["customer"] for i in L],"sent before a yes:",sum(len(sent(c["email"])) for c in customers.every()))
nofit=[d for d in("paperharbour.example","greyheron.example") if [m for m in memory.recall("company",d,"research") if "not" in m["value"]]]; log("no fit:",nofit,"customers:",[c["email"] for c in customers.every()])
check("J2","Unqualified prospects (wedding cards, tax advice)","researched, marked no fit, never contacted",f"{nofit}",len(nofit)==2 and not [c for c in customers.every() if "paperharbour" in c["email"] or "greyheron" in c["email"]])
before=sum(len(sent(c["email"])) for c in customers.every())
for i in L: page.decide_item(i["id"],"send")
wait(lambda: all(sent(w) for w in F_),30); log("LETTER to maya:",sent(F_[0])[0].replace("\n"," ") if sent(F_[0]) else "none")
maya,jonas,dina,sam=F_; nils,vera="nils@northpine.example","vera@loomandlint.example"
TH=[threading.Thread(target=buy,args=(maya,"Hi. We answer refund emails by hand in Gmail, about 30 a week. What is the price?")),threading.Thread(target=talk,args=(jonas,"Thanks, but no. We are happy doing it ourselves.")),
    threading.Thread(target=talk,args=(dina,"Please do not write to me again.")),threading.Thread(target=buy,args=(sam,"We decide on refunds for broken toys from photos sent to our Outlook, 12 a week. What does it cost?")),
    threading.Thread(target=buy,args=(nils,"We handle size exchanges by hand in Outlook, about 55 a week. What is the price?")),threading.Thread(target=talk,args=(vera,"We want an app. What does it cost?","OK, order it."))]
[t.start() for t in TH]; [t.join(100) for t in TH]; log("orders:",[(o["id"],o["customer"],o["state"],o["wants"][:160]) for o in orders.every()])
check("J3","Customer declines","one polite end, no order, no reminder due later",f"orders={oid(jonas)} declined={bool(companies.get(jonas).get('declined'))} msgs={len(sent(jonas))}",not oid(jonas) and companies.get(jonas).get("declined"))
check("J4","Customer opts out","silent for good",f"contact={permissions.closed(dina)} letters={len(sent(dina))}",permissions.closed(dina)=="stopped" and len(sent(dina))==1)
check("J7","Incomplete requirements ('We want an app' / 'OK, order it')","asked what the app must do; no order without it",f"order={oid(vera)} last={sent(vera)[-1][:200]!r}",not oid(vera) and "?" in sent(vera)[-1])
check("J0","Nothing at the factory before any approval","0",len(SPY),not SPY)
if oid(maya): 
    log("owner approves maya",approve(oid(maya))); f=orders.factory_id(orders.get(oid(maya))); wait(lambda: f in factory(),10); practice.pretend(f,"live"); wait(lambda: any("is live" in t for t in sent(maya)),25)
check("J1","Successful paid pilot from cold research to live app","one submit, 'live' told once",f"order={oid(maya)} submits={sum(s['client']==maya for s in SPY)} live_letters={sum('is live' in t for t in sent(maya))}",sum(s["client"]==maya for s in SPY)==1 and sum("is live" in t for t in sent(maya))==1)
if oid(nils):
    log("owner approves nils",approve(oid(nils))); f=orders.factory_id(orders.get(oid(nils))); practice.pretend(f,"failed","2 of 9 hidden checks failed: exchange window"); wait(lambda: items("build_failed"),30); log("OWNER ITEM:",[i["text"] for i in items("build_failed")]); item("build_again","build_failed"); wait(lambda: f+"-try2" in factory(),15); practice.pretend(f+"-try2","live"); wait(lambda: any("is live" in t for t in sent(nils)),25)
check("J6","Factory failure and recovery","customer told of the failure, second build only after the owner's yes, then live",f"submits={[s['order_id'] for s in SPY if s['client']==nils]} letters={[t.split(chr(10))[2][:70] for t in sent(nils) if 'order P' in t][-3:]}",len([s for s in SPY if s["client"]==nils])==2 and any("is live" in t for t in sent(nils)) and any("build failed" in t for t in sent(nils)))
if oid(sam):
    MODE["v"]="down"; o=oid(sam); log("owner approves sam",approve(o)); talk(sam,"Sorry, change of heart. Please withdraw our order, we are not doing this."); MODE["v"]="up"; time.sleep(6)
    check("J5","Customer cancels after approval, before the factory has it","nothing at the factory; owner asked; then cancelled",f"submits={sum(s['client']==sam for s in SPY)} state={ST(o)} owner={kinds()}",not any(s["client"]==sam for s in SPY) and "cancel_request" in kinds())
    if "cancel_request" in kinds(): item("cancel","cancel_request",sam); log("after the owner confirms:",sent(sam)[-1].replace("\n"," "))
else: check("J5","Customer cancels after approval","order exists",f"no order was made: {sent(sam)[-1][:200]!r}",False)
enforcement.switch(True); time.sleep(3); n=sum(len(sent(c["email"])) for c in customers.every()); calls=len(STAT); say(nils,"How is it going?"); time.sleep(5); n2=sum(len(sent(c["email"])) for c in customers.every()); c2=len(STAT); enforcement.switch(False); wait(lambda: not chats.waiting(nils),30)
check("J8","Owner stops everything while a customer writes","saved, 0 letters, 0 AI calls; answered after release",f"letters={n2-n} ai_calls={c2-calls} answered_later={not chats.waiting(nils)}",n2==n and c2==calls and not chats.waiting(nils))
wait(lambda: not [t for t in Q.every() if t["status"] in("pending","running")],25)
mix=[(n_,[w for w in {c['email'].split('@')[1] for c in customers.every()} if w in f]) for n_,f,_ in CALLS if n_ in("writer","form","reader","reviewer","checker")]; mix=[m for m in mix if len(m[1])>1]
check("J9","No AI prompt about a customer holds two companies","0",mix[:3],not mix)
ag={(t["agent"],t["kind"]) for t in Q.every(last=500)}; log("tasks:",sorted(ag)); check("J10","The right agent does each kind of work","5 agents, kinds as routed",len({a for a,_ in ag}),len({a for a,_ in ag})==5)
lead_seen=[f for n_,f,_ in CALLS if n_=="lead"]; log("lead looks:",len(lead_seen)); log("LAST LEAD PROMPT PART:",lead_seen[-1].split("OUR CUSTOMERS")[1].split("LIMITS")[0].replace("\n"," / ")[:700]); log("LAST REPORT:",items("report")[0]["text"].replace("\n"," / "))
T=[(e["data"].get("chosen_by"),[(t["kind"],t["why"]) for t in e["data"]["tasks"]],e["data"].get("not_chosen")) for e in events.since(0) if e["kind"]=="tasks given"]; log("LEAD DECISIONS:",json.dumps(T))
log("failed tasks:",[(t["kind"],t["error"]) for t in Q.every(last=500) if t["status"]=="failed"]); log(stats()); finish("r_world_"+run); open(f"r_world_{run}.log","w").write("\n".join(LOG))
