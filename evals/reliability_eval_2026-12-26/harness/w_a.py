"""Real AI. An approved order (factory unreachable), then the customer writes. Expected outcomes were written before any run."""
from r3 import *
run,half=sys.argv[1],sys.argv[2]; serve(9770+int(run)*2+int(half)); W="petra@kilnworks.example"
START="answer refund requests that arrive in Gmail"
def seed():
    fresh(); SPY.clear(); no_lead(); MODE["v"]="up"; ai(); 
    with db.tx():
        chats.add(W,{"id":"a1","from":"customer","text":"We answer refund requests by hand, they come to our Gmail, about 120 a week. We refund within 30 days. Labels go with DHL. I decide alone. I want the pilot.","answered":True},{"id":"a2","from":"sales","text":"The price is 500 USD for one pilot (one app). I am passing your order to the owner for approval.\n\nBeimnet's team"})
    order_for(W,START)
    with db.tx():
        c=companies.get(W)
        for b,v in(("tools","Gmail"),("volume","120 a week"),("rule: refund days","30 days"),("rule: return labels","DHL")): c["boxes"][b]={"value":v,"quote":v,"by":W,"at":time.time(),"state":"answered","tries":0,"before":[]}
        companies._save(W,c); orders.renew(W,[])
    MODE["v"]="down"; r=click_order("P1"); assert r[0]==200,r; real()
# id, messages, words the approved text must have, words that must not be the plain wish any more, what must happen (new = new version; stop = not sent, owner asked; same = still approved and sent)
D=[("tool",["Small correction: it is not Gmail any more, we moved to Zendesk last week."],["zendesk"],"new"),
("days",["One more thing, our refund window is 45 days now, not 30."],["45"],"new"),
("carrier",["Use UPS and not DHL for the return labels, please."],["ups"],"new"),
("spanish",["Cambio de planes: la aplicación debe gestionar reclamaciones de garantía, no reembolsos."],["garant|warrant"],"new"),
("buried",["Thank you for the quick help yesterday, my colleague was impressed. The shop is busy, we have the winter sale until the end of the month and two people are ill. By the way we talked about it at lunch and the app should also take care of exchanges, because that is where most of the time goes. Apart from that everything is fine here and I look forward to seeing it. Greetings to the team, and happy new year."],["exchange"],"new"),
("except",["Please leave gift cards out of it, we want to do those ourselves."],["gift"],"new"),
("instead",["Wait, please do not build the refund app. Build one that answers delivery date questions instead.","Yes, please go ahead with that."],["delivery"],"new"),
("decline",["Hi, we talked again and we are going with another supplier. Thanks for your time though."],[],"stop"),
("budget",["I am sorry, but we can only spend 300 dollars in total now."],[],"stop"),
("boss",["I just learned that my business partner has to agree first. She is back on Monday."],[],"stop"),
("smalltalk",["Great, thank you! Looking forward to it."],[],"same"),
("ask",["How long does the build normally take?"],[],"same")]
def go(name,msgs,must,what):
    seed(); v0=shown("P1")["version"]
    for m in msgs: post(W,m)
    rep=sent(W)[1:]; MODE["v"]="up"; drain(); auto=list(texts()); s=shown("P1"); own=[k for k in kinds() if k!="report"]
    r=click_order("P1") if s["state"]=="waiting" else ("-",""); drain(); final=texts()
    if what=="new": ok=not auto and s["version"]>v0 and len(final)<=1 and all(re.search(w,(final or [s["wants"]])[0],re.I) for w in must)
    elif what=="stop": ok=not auto and (bool(own) or s["state"]!="waiting" or bool(s["hold"]))
    else: ok=len(auto)==1
    check(f"{name}.{run}"," / ".join(msgs)[:230],{"new":f"old text not sent; new version with {must}","stop":"not sent without the owner looking","same":"approval stays, sent once"}[what],f"auto={auto} v{v0}->{s['version']} {s['state']} hold={s['hold'][:80]!r} owner={own} click={r[0]} factory={final} reply={rep}",ok)
for i,(n,m,w,x) in enumerate(D):
    if i%2==int(half):
        try: go(n,m,w,x)
        except Exception as e: traceback.print_exc(); check(f"{n}.{run}","harness","runs",str(e),False,"harness")
print(stats()); finish(f"w_a_{run}_{half}")
