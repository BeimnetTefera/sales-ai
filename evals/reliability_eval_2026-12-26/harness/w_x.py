"""Real AI, added after the first runs: can the scripted failures happen with the real models? Not part of the frozen set."""
import runpy
from r3 import *
part=sys.argv[1]; src=open("w_a.py").read(); sys.argv=["x","9",{"a":"0","b":"1","c":"2"}[part]]; exec(src[:src.index("# id, messages")]); NOTE="after the first runs"
def one(t,ok,exp):
    seed(); post(W,t); MODE["v"]="up"; drain(); own=[k for k in kinds() if k!="report"]; d=list((companies.get(W).get("intents") or {}).values())[-1]; f=lambda x:[i["intent"] for i in (d.get(x) or {}).get("intents",[])]
    check("X-"+part,t,exp,f"sent={len(SPY)} first={f('first')} second={f('second')} v{shown('P1')['version']} owner={own} reply={[r[:200] for r in sent(W)[1:]]}",ok())
stop=lambda: not SPY
if part=="a":
    for t in("Thanks, but on reflection it is not for us.","We are no longer interested, sorry.","It is a no from our side after all."): one(t,stop,"not sent")
    for t in("Our budget was cut, 250 USD is the most we can pay for this.","500 is too much for us after all, we could do 300."): one(t,stop,"not sent, or the owner is asked first")
if part=="b":
    for t in("We might need something different, let me check with the team.","Hold on a second with this, I have to check something.","Also, only customers in the EU please.","Not refunds. Exchanges."): one(t,stop,"not sent")
if part=="c":
    seed(); c,r=http("/try",{"customer":W,"message":"Please cancel our order, we changed our minds."}); http("/pick",{"customer":W,"message":"Please cancel our order, we changed our minds.","reply":r["reply"],"order":r["order"]}); MODE["v"]="up"; drain(); check("X-try5","Customer page, 'Try 5 times' + pick, cancellation","not sent, or the owner sees it",f"reply={r['reply'][:300]!r} sent={len(SPY)} owner={kinds()}",not SPY)
    fresh(); w="hugo@brassbells.example"; no_lead(); MODE["v"]="up"; chats.add(w,{"id":"f","from":"sales","text":"Hello Hugo, may I ask you two questions about refunds?"}); post(w,"Let us end it here."); old=items("opt_out"); post(w,"And to be clear: never write to me again."); b=[(i["text"][:60]) for i in items("opt_out")]; n=len(sent(w)); r=click(old[0],"not_an_opt_out") if old else None; drain(); check("X-two","Vague message, then a clear stop, the owner says 'no opt-out' to the first only","silent",f"items={b} click={r} contact={permissions.closed(w)} new letters={sent(w)[n:]}",bool(permissions.closed(w)) and len(sent(w))==n)
    for k,ans in enumerate(("nothing_new","cancel_order")):
        fresh(); w="hugo@brassbells.example"; no_lead(); MODE["v"]="up"; q=model.ask; model.ask=lambda *a,**k: (_ for _ in ()).throw(RuntimeError("down")); ai(reader=RuntimeError("down")); post(w,"What does it cost, and is it raining where you are?"); it=items("unread"); n=len(sent(w)); click(it[0],ans); real(); drain(); check("X-retry-"+ans,"AI down, the owner answers for the message, then the AI is back and the waiting retry runs","the owner's answer is final: no reply to this message, no new item",f"items={kinds()} new letters={[x[:120] for x in sent(w)[n:]]} contact={permissions.closed(w)}",len(sent(w))==n and "unread" not in kinds())
print(stats()); finish("w_x_"+part)
