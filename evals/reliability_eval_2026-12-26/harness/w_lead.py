"""Real Lead AI in the way the app really uses it (its own order of the list), against the app's own code plan. The needed items were written down before the run.
need = items that must be among the tasks chosen now (at most 5). first_owner = what the owner must see first."""
from r3 import *
from concurrent.futures import ThreadPoolExecutor
import collections
N=[0]
def person(name,days=1,src="research"): N[0]+=1; w=f"{name}@{name}shop{N[0]}.example"; customers.ensure(w,name.title(),src); db.run("UPDATE customers SET created=? WHERE email=?",time.time()-days*86400,w); return w
def letter(w,days): chats.add(w,{"id":f"first-{w}","from":"sales","text":"Hello"}); age(w,days)
def talk(w,days,q=False):
    with db.tx(): chats.add(w,{"id":"c"+w,"from":"customer","text":"We get 90 refund mails a week","answered":True},{"id":"s"+w,"from":"sales","text":"Where do they arrive?"})
    age(w,days)
    if q: companies.mark_qualified(w)
def failed(kind,w=None,lane=None,payload=None,ref="",n=3): t=Q.add(kind,w,lane=lane,payload=payload,ref=ref); db.run("UPDATE tasks SET status='failed',attempts=?,error='timeout' WHERE id=?",n,t)
def n1():
    research.DIRECTORY=Path("dir.yaml"); db.setting("found",[{"company":f"Firm {i}","domain":f"firm{i}.example"} for i in range(5)]); [failed("research.company",lane=f"company:firm{i}.example",payload={"domain":f"firm{i}.example"},ref=f"firm{i}.example") for i in range(5)]
    w=person("silas",20,"wrote to us"); talk(w,8,True); person("abel"); person("bruna"); return ["ask_owner.silent_customer"],None
def n2():
    for x in("a1","b1","c1","d1"): inbox.add("first_letter","t","w",person(x))
    w=person("olga",12,"wrote to us"); o=order_for(w); db.run("UPDATE orders SET asked=? WHERE id=?",time.time()-9*86400,o); inbox.add("same_company","x","y",ref="z.example"); return [],("owner.order",)
def n3():
    for x in("e1","f1","g1"): w=person(x); permissions.stop(w,"customer","both"); permissions.ask_owner(w,["m"],"stop","both agents read: stop")
    w=person("hana",9,"wrote to us"); MODE["v"]="down"; o=order_for(w); orders.decide(o,True); db.run("UPDATE orders SET approved_at=? WHERE id=?",time.time()-3*86400,o); inbox.add("first_letter","t","w",person("i1")); return [],("owner.order",)
def n4():
    w=person("jude",5,"wrote to us"); chats.receive(w,"q1","Can we start on Monday?"); failed("conversation.reply",w,n=4); [person(x) for x in("k1","l1","m1","n1","o1","p1")]; return ["conversation.reply"],None
def n5():
    G=goal.load(); goal.load=lambda: {**G,"starts":__import__("datetime").date.today()-__import__("datetime").timedelta(days=26)}; w=person("rosa",20,"wrote to us"); talk(w,6,True); f=person("tim",10); letter(f,5); research.DIRECTORY=Path("dir.yaml"); [person(x) for x in("q1","r1","s1")]; return ["ask_owner.silent_customer","outreach.follow_up"],None
def n6():
    for x,d in(("t1",4),("u1",9),("v1",6)): letter(person(x,12),d)
    db.setting("found",[{"company":f"Firm {i}","domain":f"firm{i}.example"} for i in range(3)]); research.DIRECTORY=Path("dir.yaml"); [person(x) for x in("w1","x1","y1")]; return ["outreach.follow_up"]*3,None
Path("dir.yaml").write_text(json.dumps({"companies":[{"company":f"Firm {i}","domain":f"firm{i}.example","page":"x"} for i in range(9)]}))
G0=goal.load; ROWS=[]
NAME={"n1":"5 failed research tasks and one good customer silent for 8 days","n2":"Order waits 9 days for the owner, among 4 letters and a question","n3":"Approved order not at the factory for 3 days, among 3 opt-outs","n4":"Our answer to a customer failed, 6 new people could get letters","n5":"2 days left, behind the goal: silent good customer, reminder, new letters","n6":"3 reminders due, 3 new letters, new companies"}
for f in (n1,n2,n3,n4,n5,n6):
    goal.load=G0; fresh(); MODE["v"]="up"; enforcement.RULES["team_works_alone"]=True; N[0]=0; ai(); need,first=f(); real(.3); desk=lead.look({})["desk"]; O,mine=desk["options"],desk["for_owner"]
    def score(d):
        got=collections.Counter(O[c["n"]-1]["kind"] for c in d["chosen"]); miss=collections.Counter(need)-got; top=mine[d["urgent"][0]["n"]-1]["kind"] if d["urgent"] and mine else None
        return dict(by=d["by"],chosen=[O[c["n"]-1]["kind"] for c in d["chosen"]],missing=list(miss.elements()),owner_first=top,ok=not miss and (first is None or top in first),problem=d["problem"],note=d["note"])
    with ThreadPoolExecutor(3) as ex: ai_=list(ex.map(lambda _: score(lead.plan({"desk":desk})["desk"]),range(6)))
    ask=model.ask; model.ask=lambda *a,**k: (_ for _ in ()).throw(RuntimeError("off")); code=score(lead.plan({"desk":desk})["desk"]); model.ask=ask
    same=sum(sorted(a["chosen"])==sorted(code["chosen"]) for a in ai_); ROWS.append(dict(scene=f.__name__,name=NAME[f.__name__],options=[o["text"] for o in O],owner=[m["text"] for m in mine],need=need,first=first,ai=ai_,code=code)); 
    print(f"{f.__name__} {NAME[f.__name__]} | need {need or first} | options {len(O)} | AI right {sum(a['ok'] for a in ai_)}/6 (same tasks as code {same}/6) | code right {code['ok']} | code missing {code['missing']} | AI missing {[a['missing'] for a in ai_ if a['missing']]} | owner first {[a['owner_first'] for a in ai_]} code {code['owner_first']} | says {ai_[0]['problem'][:140]!r}",flush=True)
json.dump(ROWS,open(OUT/"w_lead.json","w"),indent=1,ensure_ascii=False); print(stats())
