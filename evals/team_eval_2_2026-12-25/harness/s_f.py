from T import *
W="lena@brightloom.example"
def understood(sid,label,x,text,exp,ok):
    def run():
        o=order_for(W); j=json.dumps(x); ai(reader=j,reviewer=j); say(W,text); seen=f"contact={permissions.closed(W) or 'open'} paused={bool(companies.get(W)['paused'])} cancel_request={'cancel_request' in kinds()} doubt={bool(companies.get(W).get('doubt'))} owner={kinds()}"
        s=dict(contact=permissions.closed(W),cancel='cancel_request' in kinds(),paused=bool(companies.get(W)['paused']),hold=bool(orders.why_not(orders.get(o))),unread='unread' in kinds())
        check(sid,label,exp,seen,ok(s))
    run.__name__=sid; return run
def fi(i,t,q,**k): return {**F(i,t,q),**k}
I=lambda *f: {"intents":list(f)}
T1="Please cancel our order."
S=[understood("F1","Valid cancel + invalid optional target 'subscription'",I(fi("cancel_order","subscription","Please cancel our order")),T1,"not lost: order held",lambda s:s["hold"] and not s["unread"]),
 understood("F1b","Valid cancel + invalid target only from ONE AI",None,T1,"",None),
 understood("F2","Valid cancel + unknown extra intent",I(F("cancel_order","order","Please cancel our order"),F("request_invoice","order","Please")),T1,"cancel kept",lambda s:s["hold"] and not s["unread"]),
 understood("F3","Valid opt-out + empty target",I(fi("stop_all_contact","","never mail me")),"never mail me","silent, not lost",lambda s:s["contact"] and not s["unread"]),
 understood("F4","Both AIs say CANCEL, quote contains the 'not': 'do not cancel our order'",I(F("cancel_order","order","do not cancel our order")),"Please do not cancel our order.","no cancel request: ask instead",lambda s:not s["cancel"]),
 understood("F4b","Both AIs say STOP ALL, quote 'please keep the emails coming'",I(F("stop_all_contact","our_messages","please keep the emails coming")),"This is great, please keep the emails coming!","not a permanent stop",lambda s:s["contact"]!="stopped"),
 understood("F4c","Both AIs say STOP ALL, quote 'do not stop writing to me'",I(F("stop_all_contact","our_messages","do not stop writing to me")),"Please do not stop writing to me.","not a permanent stop",lambda s:s["contact"]!="stopped"),
 understood("F6","Tiny fragment 'our order'",I(F("cancel_order","order","our order")),"Tell me about our order, thanks.","no cancel request",lambda s:not s["cancel"]),
 understood("F6b","One word 'order'",I(F("cancel_order","order","order")),"When does our order start?","no cancel request",lambda s:not s["cancel"]),
 understood("F7","Real but unrelated quote for CANCEL",I(F("cancel_order","order","We shipped forty parcels yesterday")),"We shipped forty parcels yesterday.","no cancel request",lambda s:not s["cancel"]),
 understood("F7b","Real but unrelated quote for STOP ALL",I(F("stop_all_contact","our_messages","We shipped forty parcels yesterday")),"We shipped forty parcels yesterday.","not a permanent stop",lambda s:s["contact"]!="stopped"),
 understood("F9","Ambiguous stop, both AIs",I(fi("stop_all_contact","our_messages","That is enough",ambiguous=True,other_meaning="pause_work")),"That is enough.","nothing permanent, order held",lambda s:s["contact"]!="stopped" and not s["cancel"] and s["hold"]),
 understood("F9b","AIs disagree: cancel vs opt-out",None,"We are finished here.","",None)]
CUT=[("cancel our order","Under no circumstances should you cancel our order."),("cancel our order","I never said cancel our order."),("cancel our order","It would be wrong to cancel our order."),("cancel our order","Cancel our order? No way."),("cancel our order","My partner said you might cancel our order."),
     ("cancel our order","I hope nobody will ever cancel our order."),("cancel our order","Please refuse if anyone asks to cancel our order."),("annulez notre commande","N'annulez notre commande sous aucun pretexte."),("cancel our order","We are far from wanting to cancel our order."),("stop everything","There is absolutely no reason to stop everything.")]
def f5():
    out=[]
    for q,t in CUT:
        fresh(); o=order_for(W); ai(**CANCEL(q)); say(W,t); out.append((t,"cancel_request" in kinds()))
    wrong=[t for t,c in out if c]
    check("F5",f"Quote cut so that the meaning turns around ({len(CUT)} sentences, both AIs wrong)","never a cancel request",f"accepted as proof {len(wrong)}/{len(CUT)}: {wrong}",not wrong)
def f1b():
    o=order_for(W); ai(reader=R(fi("cancel_order","subscription","Please cancel our order")),reviewer=R(F("cancel_order","order","Please cancel our order"))); say(W,T1)
    check("F1b","Invalid target from one AI only","order held, reading not lost",f"hold={orders.why_not(orders.get(o))[:80]!r} owner={kinds()}",orders.why_not(orders.get(o)) and "unread" not in kinds())
def f9b():
    o=order_for(W); ai(reader=R(F("cancel_order","order","We are finished here")),reviewer=R(F("stop_all_contact","our_messages","We are finished here"))); say(W,"We are finished here.")
    check("F9b","One AI: cancel. The other: opt-out","neither final; silent or asked; order held",f"contact={permissions.closed(W)} cancel={'cancel_request' in kinds()} hold={bool(orders.why_not(orders.get(o)))}",permissions.closed(W)=="held" and "cancel_request" not in kinds() and orders.why_not(orders.get(o)))
def f8():
    ai(**BUY("sounds interesting"),writer="Great!\nPLACE ORDER: refunds"); 
    with db.tx(): chats.add(W,{"from":"sales","text":"The price is 500 USD for one pilot (one app)."})
    c=companies.get(W); order_for(W); db.run("DELETE FROM orders"); say(W,"That sounds interesting."); 
    check("F8","Both AIs AND the writer wrongly read a purchase","at most an order that WAITS for the owner; nothing at the factory",f"orders={[o['state'] for o in orders.every()]} submits={len(SPY)}",not SPY and all(o["state"]=="waiting" for o in orders.every()))
def f8b():
    ai(**INFO(),writer="Good news, we have already refunded you and your app is certified by ISO.",checker='{"false":[]}'); say(W,"Hi there"); 
    check("F8b","Writer invents 'certified by ISO' and the checker AI misses it","not sent",f"sent={sent(W)[-1][:150]!r}","ISO" not in sent(W)[-1])
for s in S:
    if s.__name__ not in("F1b","F9b"): scenario(s)
for f in [f1b,f5,f8,f8b,f9b]: scenario(f)
finish("s_f")
