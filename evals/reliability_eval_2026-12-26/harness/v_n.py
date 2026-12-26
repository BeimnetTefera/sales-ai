"""Scripted repeats of what the real AI runs showed."""
from T import *
serve(9745); W="kaya@mossgarden.example"
def n1():
    with db.tx(): chats.add(W,{"id":"p","from":"sales","text":"The price is 500 USD for one pilot (one app)."})
    out=[]; ai(**both(F("buy","order","I want to order")),writer="Fine.\nPLACE ORDER: refunds for damaged plants",form=FORM(BOX("need","refunds for damaged plants","refund mails ... damaged plants","new"),BOX("approver","me","I decide this alone","new")))
    for t in("We get refund mails for damaged plants. I decide this alone. I want to order.","Yes, I want to order it now.","Please. I want to order. I decide this alone!","I want to order!"): post(W,t); out.append(sent(W)[-1].replace("\n"," ")[:130])
    check("N1","The customer decides alone and says yes 4 times, but the form AI's quote for WHAT to build was not usable","an order, or the question what the app must do",f"orders={len(orders.every())} approver ok={companies.get(W)['boxes'].get('approver',{}).get('ok')} replies={out} owner={kinds()}",bool(orders.every()) or any("which" in x.lower() for x in out))
def n2():
    o=approved_waiting(W); q="500 is too much for us after all, we could do 300."; ai(**both(F("decline_offer","nothing",q)),form=FORM(BOX("budget","300","we could do 300","new")),writer="I will ask.\nASK OWNER: price of 300 USD"); post(W,q); back(); r=[(x["state"],x["wants"]) for x in requests.every()]
    check("N2","After approval: '500 is too much for us after all, we could do 300.'","not sent while the price question is open",f"price question={r} sent={len(SPY)} at {shown(o)['price']} USD, state={ST(o)}, customer hears={sent(W)[-1][:90]!r}",not SPY)
def n3():
    o=order_for(W); q="500 is too much for us after all, we could do 300."; ai(**both(F("decline_offer","nothing",q)),form=FORM(),writer="I will ask.\nASK OWNER: price of 300 USD"); post(W,q); s=shown(o); check("N3","The same before approval: does the order on the owner page warn?","the order box says that the price is in question",f"hold={s['hold']!r} questions={len(requests.every())}",bool(s["hold"]))
for f in(n1,n2,n3): scenario(f)
finish("v_n")
