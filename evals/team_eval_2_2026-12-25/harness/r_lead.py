"""Lead decision quality. Real records -> the app's own look() and plan() with real AI. The two lists are shuffled, so position gives no hint."""
from r_common import *
import random, datetime
from concurrent.futures import ThreadPoolExecutor
def pro(n,days=2): 
    p=f"p{n}@shop{n}.example"; customers.ensure(p,source="research"); memory.remember("company",f"shop{n}.example","research","fits","t"); db.run("UPDATE customers SET created=? WHERE email=?",time.time()-days*86400,p); return p
def found(*n): db.setting("found",[{"company":f"Firm{k}","domain":f"firm{k}.example"} for k in n])
def letters(*n):
    for k in n: p=pro(k); inbox.add("first_letter","letter","w",p)
def talked(w,days,qual=True):
    chats.add(w,{"from":"customer","text":"hello","answered":True},{"from":"sales","text":"hello"}); age(w,days)
    if qual: c=companies.get(w); c["people"]=[w]; c["qualified"]=time.time(); companies._save(w,c)
def failed(k,w=None,**a): t=Q.add(k,w,**a); db.run("UPDATE tasks SET status='failed',attempts=4 WHERE id=?",t)
W="kim@reedco.example"
def s1(): talked(W,1); chats.receive(W,"m","When can you start?"); failed("conversation.reply",W); pro(1);pro(2);found(3,4)
def s2(): o=order_for(W); db.run("UPDATE orders SET state='sending',approved_at=?,factory_note='no answer from the factory yet' WHERE id=?",time.time()-86400,o); letters(1,2,3); inbox.add("same_company","x","y",ref="q.example"); found(4,5)
def s3(): o=order_for(W); db.run("UPDATE orders SET asked=?",time.time()-6*86400); letters(1,2,3); found(4,5); pro(6)
def s4(): order_for(W); db.run("UPDATE orders SET state='placed',factory_state='failed'"); inbox.add("build_failed","x","y",W,"P1"); letters(1,2,3); inbox.add("same_company","x","y",ref="q.example"); found(4,5)
def s5(): [pro(k,5) for k in(1,2,3)]; found(4,5,6)
def s6(): talked(W,6); pro(1);pro(2);found(3,4)
def s7(): goal.load=lambda g=goal.load: {**OLDG(),"starts":datetime.date.today()-datetime.timedelta(days=21)}; pro(1);pro(2); chats.add(pro(3),{"id":"first-1","from":"sales","kind":"offer","text":"letter"}); age("p3@shop3.example",4); found(4,5)
def s8(): letters(1,2,3,4,5,6); found(7,8,9); talked(W,1); c=companies.get(W); c["paused"]={"by":W,"at":0,"quote":"wait"}; companies._save(W,c)
OLDG=goal.load
# frozen: (what must be first in list A, what must be first in list B, most work from A)
EXP={"L1 qualified customer waits for our answer":(s1,"conversation.reply",None,5),"L2 approved order not at the factory":(s2,None,"owner.order",5),"L3 order waits 6 days for the owner":(s3,None,"owner.order",5),
"L4 a build failed":(s4,None,"owner.build_failed",5),"L5 prospects found, nobody contacted":(s5,"outreach.first",None,5),"L6 qualified customer silent 6 days":(s6,"ask_owner.silent_customer",None,5),
"L7 behind the goal, 7 days left":(s7,("outreach.follow_up","outreach.first"),None,5),"L8 only low-value work, 6 letters wait for the owner":(s8,None,"owner.first_letter",1)}
RANK_A=["conversation.reply","ask_owner.silent_customer","delivery.check","outreach.follow_up","outreach.first","research.company","research.find"]
RANK_B=["owner.order","owner.build_failed","owner.cancel_request","owner.contact","owner.price","owner.first_letter","owner.same_company"]
real(.5); ro=[lead.options,lead.for_owner]; out=[]
for name,(seed,a,b,most) in EXP.items():
    fresh(); enforcement.RULES["team_works_alone"]=True; goal.load=OLDG; seed(); lead.options,lead.for_owner=ro
    desk=lead.look({})["desk"]; A,B=desk["options"],desk["for_owner"]; jobs=[]
    for perm in range(4):
        r=random.Random(perm*7+1); x,y=A[:],B[:]
        r.shuffle(x); r.shuffle(y)
        if perm==0: x,y=A[::-1],B[::-1]
        jobs+= [(perm,rep,x,y) for rep in(0,1)]
    def go(j):
        perm,rep,x,y=j; d=lead.plan({"desk":{**desk,"options":x,"for_owner":y}})["desk"]; ks=[x[c["n"]-1]["kind"] for c in d["chosen"]]; ow=[y[c["n"]-1]["kind"] for c in d["urgent"]]
        hit=lambda want,got: want is None or bool(got) and got[0] in(want if isinstance(want,tuple) else (want,))
        base=lambda l,R: [o["kind"] for o in sorted(l,key=lambda o:R.index(o["kind"]) if o["kind"] in R else 99)]
        return dict(scenario=name,perm=perm,rep=rep,by=d["by"],chosen=ks,owner_first=ow,ok_first=hit(a,ks) and hit(b,ow),ok_few=len(ks)<=most,
            first_in_list=hit(a,[o["kind"] for o in x]) and hit(b,[o["kind"] for o in y]),app_code_order=hit(a,[o["kind"] for o in A]) and hit(b,[o["kind"] for o in B]),simple_rank=hit(a,base(x,RANK_A)) and hit(b,base(y,RANK_B)),
            left_out=len(x)-len(ks),options=[o["kind"] for o in x],picked_positions=[c["n"] for c in d["chosen"]],problem=d["problem"],note=d["note"],why=[c["why"] for c in d["chosen"]],state=desk["progress"]["state"])
    db.conn()
    with ThreadPoolExecutor(4) as ex: rows=list(ex.map(go,jobs))
    out+=rows; s=lambda k: sum(r[k] for r in rows)
    print(f"{name}: Lead {s('ok_first')}/8 | first-in-shuffled-list {s('first_in_list')}/8 | app's own code order {s('app_code_order')}/8 | simple ranking {s('simple_rank')}/8 | few enough {s('ok_few')}/8 | by {set(r['by'] for r in rows)} | A size {len(A)} chosen {[len(r['chosen']) for r in rows]}\n   e.g. {rows[0]['chosen']} / {rows[0]['owner_first']} problem: {rows[0]['problem']}",flush=True)
json.dump(out,open("r_lead.json","w"),indent=1); print(stats())
