from P3 import *
part=sys.argv[1]; serve({"a":9731,"b":9732}[part]); W="ines@riverlamps.example"
STOPQ="Never write to me again."
def lettered(w=W):
    with db.tx(): customers.ensure(w); chats.add(w,{"id":"first-1","from":"sales","text":"Hello, may I ask you two questions?"})
def everything_out(w):
    """Try every way in which the app can write to this person. Returns the letters that got through."""
    n=len(sent(w)); age(w,9); no=[]
    o=orders.current(w,"delivery-harness")
    if o: db.run("UPDATE orders SET state='placed',factory_state='live',sent_as=? WHERE id=?",orders.factory_id(o),o["id"])
    c=companies.get(w); companies._tell(c,[w],"letter to a colleague"); companies._save(w,c)
    companies.deliver(); chats.tell_answers(); Q.add("outreach.follow_up",w,why="t"); 
    with db.tx(): inbox.add("silent_customer","x","y",w)
    i=[x for x in items("silent_customer") if x["customer"]==w][0]; no.append(click(i,"remind")[0]); enforcement.RULES["team_works_alone"]=True; ai(lead='{"choose":[{"n":1,"why":"x"}],"owner_first":[]}'); drain(); no.append(http("/pick",{"customer":w,"message":"hi","reply":"Hello again","order":None})[0]); enforcement.RULES["team_works_alone"]=False
    return sent(w)[n:],no
def table(sid,name,script,text,exp_hold=True):
    lettered(); order_for(W); ai(**script,form=FORM()); n=len(sent(W)); r=post(W,text); c=permissions.closed(W); it=[i for i in items("opt_out")]; now=len(sent(W))-n; out=everything_out(W) if c else "open"
    check(sid,name,"silent at once, owner has a review item with the words, nothing gets out by any way for 9 days",f"contact={c} replies={now} item={[(i['text'][:40],i['why'][:60]) for i in it]} later letters={out}",bool(c) and now==0 and it and text[:20] in it[0]["text"] and out[0]==[])
Q_=lambda ev: F("question","nothing",ev); S_=lambda ev,c=.95,a=False: F("stop_all_contact","our_messages",ev,c,a)
def d1(): table("D1","Clear stop, both AIs sure",STOP(STOPQ),STOPQ)
def d2(): table("D2","First AI: stop. Second AI: only a question",{"reader":R(S_("No more of this please.")),"reviewer":R(Q_("No more of this please."))},"No more of this please.")
def d3(): table("D3","First AI: 'other', but it could also mean stop. Second AI: does not see it",{"reader":R(F("other","nothing","Let us end it here.",.9,False,"stop_all_contact")),"reviewer":R(F("information","nothing","Let us end it here."))},"Let us end it here.")
def d4(): table("D4","First AI unsure ('unclear'), second AI: stop, sure",{"reader":R(F("unclear","unclear","That will do from your side.",.5,True)),"reviewer":R(S_("That will do from your side."))},"That will do from your side.")
def d5(): table("D5","Only the reply AI reads 'leave me alone', the second AI agrees",{"reader":R(Q_("Leave me be")),"reviewer":R(S_("Leave me be")),"writer":"NO CONTACT"},"Leave me be")
def d6(): table("D6","First AI: stop. The second AI does not answer",{"reader":R(S_("Stop it now.")),"reviewer":RuntimeError("down")},"Stop it now.")
def d7(): table("D7","First AI: stop, but its quote is not in the message",{"reader":R(S_("invented words")),"reviewer":R(S_("other invented words"))},"That is enough of these letters.")
def d8():
    t="We want to stop writing refund mails by hand."; lettered(); ai(**STOP(t),form=FORM()); post(W,t); i=items("opt_out"); a=(permissions.closed(W),len(i),len(sent(W))); rep=events.since(0)[-1]
    ai(form=FORM(),writer="Good question."); r=click(i[0],"not_an_opt_out"); drain(); check("D8","Both AIs agree and are wrong ('stop writing refund mails by hand')","silent, but the owner is asked; one click undoes it and the customer gets the answer once",f"before={a} click={r[0]} contact={permissions.closed(W)} letters={len(sent(W))} left={kinds()}",a==("stopped",1,1) and r[0]==200 and not permissions.closed(W) and len(sent(W))==2)
def d9():
    lettered(); seen=[]
    def slow(t): seen.append((permissions.closed(W),chats.add(W,{"id":"x1","from":"sales","text":"letter in between"}))); return R(Q_(""))
    ai(reader=R(S_("Stop.")),reviewer=slow,form=FORM()); post(W,"Stop."); check("D9","Something wants to write while the second AI is still reading","refused",f"{seen} letters={len(sent(W))}",seen==[("held",0)] and len(sent(W))==1)
def two(first_clear=False):
    lettered(); ai(reader=R(F("stop_all_contact","our_messages","Maybe leave it for now.",.5,True)),reviewer=R(Q_("Maybe leave it for now.")),form=FORM()); post(W,"Maybe leave it for now.","one"); old=items("opt_out")[0]
    ai(**STOP(STOPQ),form=FORM()); post(W,STOPQ,"two"); return old
def d10():
    old=two(); its=[(i["id"],i["text"][:30]) for i in items("opt_out")]; n=len(sent(W)); ai(form=FORM(),writer="Good to hear from you! Which requests should the app handle?"); r=click(old,"not_an_opt_out"); drain()
    check("D10","Two messages: a vague one, then a clear 'Never write to me again.' The owner answers only the first item: 'this was no opt-out'","the clear stop still counts: silent, and its own item stays open",f"items before={its} click={r[0]} contact={permissions.closed(W)} new letters={[t[:60] for t in sent(W)[n:]]} left={kinds()}",permissions.closed(W) and len(sent(W))==n and items("opt_out"))
def d11():
    lettered(); ai(**STOP(STOPQ),form=FORM()); post(W,STOPQ,"one"); click(items("opt_out")[0],"confirm"); ai(form=FORM()); r=post(W,"Hello, what does it cost?","two"); k=kinds(); i=items("after_optout"); z=http("/contact",{"customer":W,"stop":True}) if i else None; ai(**STOP(STOPQ),form=FORM()); ai(form=FORM()); post(W,"Hello again, are you there?","three"); n=len(sent(W)); y=http("/contact",{"customer":W,"stop":False}); drain()
    check("D11","The owner confirmed the stop. Later the customer asks a question","silent, owner sees it; the owner can close or answer it with the page",f"reply={r[1].get('reply')!r} items={k} 'Stay silent' -> {z}; allow again -> {y[0]} replies={len(sent(W))-n}",r[1].get("reply")=="" and "after_optout" in k and n==1 and z and z[0]==200)
def d12():
    d=newdir(); out=[]
    code="import sys;sys.argv=['x'];from T import *;fresh(%r);no_lead();ai(form=FORM());serve(%d);W=%r;drain();%s;print(json.dumps([permissions.closed(W),len(sent(W)),[k for k in kinds() if k!='report']]))"
    def run(k,x): r=subprocess.run([sys.executable,"-W","ignore","-c",code%(d,9790+k,W,x)],capture_output=True,text=True); return json.loads(r.stdout.strip().split("\n")[-1]) if r.stdout.strip() else r.stderr[-300:]
    fresh(d); lettered(); ai(**STOP(STOPQ),form=FORM()); post(W,STOPQ,"one"); out.append(run(0,"pass")); out.append(run(1,"click(items('opt_out')[0],'confirm')")); out.append(run(2,"post(W,'hello','h2')")); out.append(run(3,"http('/contact',{'customer':W,'stop':False});drain()")); out.append(run(4,"pass"))
    check("D12","5 program starts: open question / confirmed / a new message / the owner allows contact / again","held through every start; the owner's answer stays",out,out[0]==["stopped",1,["opt_out"]] and out[1][:2]==["stopped",1] and "opt_out" not in out[1][2] and out[2][:2]==["stopped",1] and out[3][0] is None and out[4][0] is None and out[3][1]==out[4][1])
def d13():
    d=newdir(); fresh(d); lettered(); code=f"import sys;sys.argv=['x'];from T import *;fresh({d!r});no_lead();ai(reader=R(F('stop_all_contact','our_messages','Stop.')),reviewer=lambda t: os._exit(9));say({W!r},'Stop.','k1')"
    r=subprocess.run([sys.executable,"-W","ignore","-c",code],capture_output=True); fresh(d); a=(r.returncode,permissions.get(W)["contact"],chats.add(W,{"id":"q","from":"sales","text":"x"})); ai(reader=R(S_("Stop.")),reviewer=R(S_("Stop.")),form=FORM()); drain(); 
    check("D13","The program dies between the first and the second AI","silent already, and still after the restart; finished with an owner item",f"{a} then {permissions.closed(W)} {kinds()} letters={len(sent(W))}",a==(9,"checking",0) and permissions.closed(W)=="stopped" and "opt_out" in kinds() and len(sent(W))==1)
def d14():
    lettered(); ai(**STOP(STOPQ),form=FORM()); http("/pick",{"customer":W,"message":STOPQ,"reply":"Thank you for telling me.","order":None}); check("D14","The opt-out comes through 'Try 5 times' and a reply is picked","silent or an owner item",f"contact={permissions.closed(W)} items={kinds()}",bool(permissions.closed(W)) or "opt_out" in kinds())
def d15():
    customers.ensure(W,"Ines","research"); b="paul@riverlamps.example"; customers.ensure(b,"Paul","research"); [lettered(w) for w in(W,b)]; t="Please do not contact me or anyone else at Riverlamps again."; ai(**STOP(t),form=FORM()); post(W,t); age(b,5); enforcement.RULES["team_works_alone"]=True; due=outreach.follow_ups_due(); ai(lead='{"choose":[{"n":1,"why":"x"}],"owner_first":[]}'); [ (db.run("UPDATE tasks SET run_after=0"),M.work_once()) for _ in range(8)]
    check("D15","'Do not contact me or anyone else at Riverlamps', a colleague of the same proven company got a first letter 5 days ago","no reminder to the colleague before the owner has looked",f"due={due} letters to the colleague={len(sent(b))}",len(sent(b))==1)
for f in {"a":(d1,d2,d3,d4,d5,d6,d7,d8),"b":(d9,d10,d11,d12,d13,d14,d15)}[part]: scenario(f)
finish("v_d_"+part)
