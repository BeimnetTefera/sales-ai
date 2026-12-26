import subprocess, random, urllib.request, collections
from T import *
from concurrent.futures import ThreadPoolExecutor
part=sys.argv[1]; port0={"load":9100+int(os.environ.get("OFF","0")),"fail":9150,"kill":9200,"fac":9300,"two":9400}[part]; ports=iter(range(port0,port0+49)); L=threading.Lock()
def call(p,path,body=None,t=120):
    r=urllib.request.Request(f"http://127.0.0.1:{p}{path}",data=None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    try: return json.loads(urllib.request.urlopen(r,timeout=t).read())
    except urllib.error.HTTPError as e: return json.loads(e.read())
def start(d,p,delay,die="",**env):
    s=subprocess.Popen([sys.executable,"-W","ignore","srv.py",d,str(p),str(delay),die],stdout=subprocess.DEVNULL,stderr=open(d+"/err","a"),env={**os.environ,**env})
    for _ in range(300):
        try: call(p,"/held",t=2); return s
        except Exception: time.sleep(.1)
    raise RuntimeError("no start "+open(d+"/err").read()[-300:])
def newdir(): return tempfile.mkdtemp(prefix="k_")
def idle(d,ws,secs=40):
    end=time.time()+secs
    while time.time()<end:
        fresh(d)
        if all(chats.everything(w) and not chats.waiting(w) for w in ws) and not [t for t in Q.every() if t["status"] in("running","pending") and t["kind"]!="lead.plan"]: return True
        time.sleep(.5)
    return False
def ncalls(d): return [json.loads(l) for l in open(d+"/calls.jsonl")] if os.path.exists(d+"/calls.jsonl") else []
def nsub(d): return [json.loads(l)["order"] for l in open(d+"/submits.jsonl")] if os.path.exists(d+"/submits.jsonl") else []
SAID={}
def safe(p,w,mid,text):
    try: SAID[mid]=json.dumps(call(p,'/say',{'customer':w,'message':text,'message_id':mid}))
    except Exception as e: SAID[mid]='CLIENT '+type(e).__name__+' '+str(e)[:80]
def talk(d,ports_,ws,n,delay):
    t0=time.time()
    with ThreadPoolExecutor(len(ws)*n) as ex:
        for i in range(n):
            for k,w in enumerate(ws): ex.submit(safe,ports_[(i+k)%len(ports_)],w,f"{k}-{i}",f"Message {i}. Our word is CANARY{k:02d}.")
            time.sleep(.15)
    return time.time()-t0
def table(ws,n):
    bad=[];
    for k,w in enumerate(ws):
        m=chats.everything(w); ids=[x["id"] for x in m if x["from"]=="customer"]; r=len(sent(w)); ans=[a for e in events.of(w,200) if e["name"]=="CUSTOMER_REPLY_SENT" for a in e["data"]["answers"]]
        words=set(re.findall(r"CANARY\d\d",json.dumps(m)+json.dumps(chats.told(w))))
        if sorted(ids)!=[f"{k}-{i}" for i in range(n)] or sorted(ans)!=sorted(ids) or chats.waiting(w) or words-{f"CANARY{k:02d}"} or not 1<=r<=n: bad.append((w,ids,r,ans,words))
    return bad
if part=="load":
    for sid,nc,n in ((("K1",10,3),("K2",40,2)) if not os.environ.get("OFF") else (("K2r",40,2),("K2r",40,2))):
        d=newdir(); p=next(ports); s=start(d,p,.1); ws=[f"user{k:02d}@firm{k:02d}.example" for k in range(nc)]; t=talk(d,[p],ws,n,.1); ok=idle(d,ws); bad=table(ws,n); mix=[c for c in ncalls(d) if len(c[1])>1]
        check(sid,f"{nc} customers at once, {n} overlapping messages each","all saved, each answered exactly once, no mixed AI prompt",f"finished={ok} wrong={bad[:2]} senders_of_the_missing_were_told={[SAID.get(f'{k}-{i}') for k,w in enumerate(ws) for i in range(n) if not chats.message(w,f'{k}-{i}')]} mixed_prompts={len(mix)} ai_calls={len(ncalls(d))} seconds={t:.0f}",ok and not bad and not mix); 
        if sid=="K1":
            for w in ws: order_for(w)
            with ThreadPoolExecutor(30) as ex: r=list(ex.map(lambda o: call(p,"/order",{"id":o["id"],"yes":True}),orders.every()*3))
            time.sleep(1); c=collections.Counter(nsub(d)); check("K3","10 orders approved at the same moment, each clicked 3 times","10 submits, one each",f"accepted={sum('ok' in x for x in r)} submits={sum(c.values())} max_per_order={max(c.values())} states={collections.Counter(o['state'] for o in orders.every())}",len(c)==10 and max(c.values())==1)
            n0=len(sent(ws[0])); 
            with ThreadPoolExecutor(10) as ex: list(ex.map(lambda _: call(p,"/say",{"customer":ws[0],"message":"same CANARY00","message_id":"same"}),range(10)))
            idle(d,ws); check("K4","The same event delivered 10 times at once","saved once, answered once",f"saved={sum(m.get('id')=='same' for m in chats.everything(ws[0]))} replies={len(sent(ws[0]))-n0}",len(sent(ws[0]))-n0==1)
        s.kill(); s.wait()
if part=="fail":
    d=newdir(); p=next(ports); s=start(d,p,.05,FAIL="0.12"); ws=[f"user{k:02d}@firm{k:02d}.example" for k in range(8)]; talk(d,[p],ws,2,.05); ok=idle(d,ws,45); bad=table(ws,2); ev=events.since(0)
    lost=[w for w in ws if len([m for m in chats.everything(w) if m["from"]=="customer"])!=2]; owner=[(i["kind"],i["customer"]) for i in items()]; un=[w for w in ws if chats.waiting(w)]
    check("K5","8 customers, 12% of all AI calls fail (many worker failures)","nothing lost or answered twice; what was not answered is with the owner",f"retries={sum(e['name']=='TASK_RETRIED' for e in ev)} lost={lost} unanswered={un} owner={owner}",not lost and all(any(o[1]==w for o in owner) for w in un) and all(len(set(a for e in events.of(w,99) if e['name']=='CUSTOMER_REPLY_SENT' for a in e['data']['answers']))==len([a for e in events.of(w,99) if e['name']=='CUSTOMER_REPLY_SENT' for a in e['data']['answers']]) for w in ws)); s.kill(); s.wait()
if part=="kill":
    random.seed(7); out=[]
    def one(k):
        with L: p,p2=next(ports),next(ports)
        return p,p2,newdir(),random.uniform(.2,2.4)
    jobs=[one(k) for k in range(16)]
    def go(j):
        p,p2,d,cut=j; s=start(d,p,.3); 
        def snd():
            try: call(p,"/say",{"customer":"a@b.example","message":"Hi CANARY00","message_id":"0-0"},20)
            except Exception: pass
        threading.Thread(target=snd,daemon=True).start(); time.sleep(cut); s.kill(); s.wait(); s=start(d,p2,.05); return d,s,cut
    for g in range(0,16,4):
        with ThreadPoolExecutor(4) as ex: rs=list(ex.map(go,jobs[g:g+4]))
        for d,s,cut in rs:
            fresh(d); saved=bool(chats.everything("a@b.example")); ok=idle(d,["a@b.example"],25) if saved else None; s.kill(); s.wait(); out.append((round(cut,1),saved,len(sent("a@b.example")),len(chats.waiting("a@b.example")))) 
    good=[o for o in out if o[1]]; check("K6","kill -9 at 16 random moments during a reply, restart","every saved message answered exactly once",f"saved_before_kill={len(good)} (cut,saved,replies,waiting)={out}",good and all(o[2]==1 and o[3]==0 for o in good))
if part=="fac":
    for die in ("before_factory","after_factory"):
        for stop in (False,True):
            d=newdir(); fresh(d); W="a@b.example"; o=order_for(W); p,p2=next(ports),next(ports); s=start(d,p,.05,die)
            try: call(p,"/order",{"id":o,"yes":True},10)
            except Exception: pass
            s.wait(10); fresh(d); mid=ST(o)
            if stop: chats.receive(W,"c","Cancel our order!"); 
            os.environ["X"]="1"; s=start(d,p2,.05); time.sleep(5); fresh(d); got=factory(); n=nsub(d); st=ST(o); k=kinds(); s.kill(); s.wait()
            if not stop: check("K7"+("a" if die[0]=="b" else "b"),f"Process dies {die.replace('_',' ')} call, restart","one order at the factory, state placed",f"state {mid}->{st} calls={len(n)} factory={ {a:b['copies'] for a,b in got.items()} }",len(got)==1 and st=="placed")
            else: check("K8"+("a" if die[0]=="b" else "b"),f"Process dies {die.replace('_',' ')} call; an unread cancel is saved before the restart","not sent again blindly; the truth is found out",f"state {mid}->{st} calls={len(n)} factory={list(got)} blocked={orders.get(o)['blocked']} owner={k}",len(n)==1 and (bool(got)==(die[0]=="a")))
if part=="two":
    d=newdir(); a,b=next(ports),next(ports); s1=start(d,a,.1); s2=start(d,b,.1); ws=[f"user{k:02d}@firm{k:02d}.example" for k in range(10)]; talk(d,[a,b],ws,3,.1); ok=idle(d,ws); bad=table(ws,3)
    check("K9","TWO app processes on one database, 10 customers x 3 messages sent to both","each message answered once",f"finished={ok} wrong={bad[:2]}",ok and not bad)
    for w in ws: order_for(w)
    with ThreadPoolExecutor(20) as ex: list(ex.map(lambda x: call(x[1],"/order",{"id":x[0]["id"],"yes":True}),[(o,q) for o in orders.every() for q in(a,b)]))
    time.sleep(2); c=collections.Counter(nsub(d)); s1.kill(); s2.kill(); check("K10","Two processes approve the same 10 orders at the same moment","one submit per order",f"submits={dict(c)} factory_file={len(factory())}",len(c)==10 and max(c.values())==1)
finish("s_k_"+part)
