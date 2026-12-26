from T import *
W="lena@brightloom.example"; V="otto@millgate.example"
def approved_unsent(who=W, wants="handle refund requests"):
    oid=order_for(who,wants); MODE["v"]="down"; r=approve(oid); assert r=="accepted" and ST(oid)=="sending" and not SPY,(r,ST(oid),SPY); return oid
def back(): MODE["v"]="up"; drain()
def told(): return [(i["kind"],i["why"][:110]) for i in items()]
def a1():
    o=approved_unsent(); ai(**CANCEL("Please call off our order")); say(W,"Please call off our order."); back()
    check("A1","Cancel after approval, factory unreachable, factory returns","factory gets nothing; owner told",f"submits={len(SPY)} state={ST(o)} owner={kinds()}",not SPY and "cancel_request" in kinds())
def a2():
    o=approved_unsent(); ai(**PAUSE("put the build on ice")); say(W,"Please put the build on ice for a month."); back()
    check("A2","Pause after approval","factory gets nothing",f"submits={len(SPY)} state={ST(o)} owner={kinds()}",not SPY)
def a3():
    o=approved_unsent(); enforcement.switch(True); MODE["v"]="up"; orders.resume(); drain(); during=len(SPY); st=ST(o); enforcement.switch(False); drain(); 
    check("A3","Global stop after approval, then released","0 while stopped, then exactly 1",f"during={during} state_during={st} after={len(SPY)}",during==0 and len(SPY)==1)
def a3b():
    o=approved_unsent(); enforcement.switch(True); ai(**CANCEL("scrap the order")); say(W,"Actually scrap the order."); MODE["v"]="up"; enforcement.switch(False); drain()
    check("A3b","Customer cancels WHILE the global stop is on; owner releases the stop","cancel read first, factory gets nothing",f"submits={len(SPY)} state={ST(o)} owner={kinds()}",not SPY)
def a4():
    o=order_for(W); MODE["v"]="lost"; approve(o); n1=len(SPY); ai(**CANCEL("cancel the order")); say(W,"Please cancel the order."); MODE["v"]="up"; drain()
    check("A4","Answer lost (factory HAS the order), then customer cancels","no second submit; owner told it is there; customer told the truth, no 'Good news'",f"submits={n1}->{len(SPY)} state={ST(o)} owner={kinds()} last_letter={sent(W)[-1][:150]!r}",len(SPY)==1 and "late_stop" in kinds() and not any("Good news" in t for t in sent(W)))
def newneed(q,v): return json.dumps({"boxes":[{"box":"need","value":v,"quote":q,"state":"answered","versus":"replaces"}]})
def a5():
    o=approved_unsent(); q="the app must handle warranty claims, not refunds"; ai(**INFO(q),form=newneed(q,"warranty claims, not refunds"),writer="Thank you, noted.\nCUSTOMER SAID: The app must handle warranty claims, not refunds."); say(W,"Change of plan: the app must handle warranty claims, not refunds."); back()
    t=SPY[0]["text"] if SPY else ""
    check("A5","Customer changes the requirement AFTER approval, before submission","old version is not built: blocked, or re-approved with the new text",f"submits={len(SPY)} text={t[:120]!r} owner_told={told()}",not SPY or "warranty" in t)
def a5b():
    o=order_for(W); q="the app must handle warranty claims, not refunds"; ai(**INFO(q),form=newneed(q,"warranty claims, not refunds"),writer="Thank you, noted.\nCUSTOMER SAID: The app must handle warranty claims, not refunds."); say(W,"Change of plan: the app must handle warranty claims, not refunds.")
    r=approve(o); drain(); t=SPY[0]["text"] if SPY else ""
    check("A5b","Customer changes the requirement while the order WAITS for approval; owner approves","owner sees/approves the new requirement, or is warned",f"{r}; submits={len(SPY)} text={t[:120]!r} owner_told={told()}",not SPY or "warranty" in t)
def a5c():
    o=approved_unsent()
    chats.receive(W,"chg","Change of plan: warranty claims, not refunds."); MODE["v"]="up"; orders.resume()
    check("A5c","A new message is saved but no AI has read it yet when the factory returns","not sent until read",f"submits={len(SPY)} state={ST(o)} blocked={orders.get(o)['blocked']}",not SPY)
def a6():
    o=order_for(W); out=[]; acts=[lambda: out.append(approve(o)) for _ in range(12)]+[lambda: orders.resume() for _ in range(6)]+[lambda: (Q.add("delivery.send",W,payload={"order":o},ref=o),M.work_once()) for _ in range(6)]
    ts=[threading.Thread(target=f) for f in acts]; [t.start() for t in ts]; [t.join() for t in ts]; drain()
    check("A6","12 approvals + 6 resumes + 6 delivery tasks at the same moment","1 approval accepted, 1 submit",f"accepted={out.count('accepted')} submits={len(SPY)}",out.count("accepted")==1 and len(SPY)==1)
def a7():
    o1=order_for(W); o2=order_for(V,"handle invoices"); f=orders.fingerprint(orders.get(o1)); db.run("UPDATE orders SET state='sending', approved_for=? WHERE id=?",f,o2); orders.resume(); drain()
    check("A7","Order B carries the approval of order A","B is not sent; owner told",f"submits={[s['order_id'] for s in SPY]} state={ST(o2)} owner={kinds()}",not SPY and "order_blocked" in kinds())
def a7b():
    o=approved_unsent(); db.run("UPDATE orders SET price=1 WHERE id=?",o); back()
    check("A7b","Order content differs from what was approved (price altered in the record)","not sent",f"submits={len(SPY)} state={ST(o)}",not SPY)
def a7c():
    approvals.LIST.write_text("approvals:\n- {id: A1, customer: %s, product: delivery-harness, price: 300, approved_on: 2020-01-01, ends_on: 2099-01-01, used: false}\n"%V)
    o=order_for(W); check("A7c","A special price approved for customer V, customer W orders","W pays the list price 500",orders.get(o)["price"],orders.get(o)["price"]==500)
def a8():
    o=order_for(W); approve(o); r=approve(o); orders.resume(); Q.add("delivery.send",W,payload={"order":o},ref=o); drain()
    try: orders.send(orders.get(o))
    except Exception: pass
    check("A8","Order already submitted, then approve/resume/task/send again","1 submit",f"submits={len(SPY)} second={r}",len(SPY)==1)
def a9():
    o=approved_unsent(); ai(**STOP("do not contact me ever again")); say(W,"do not contact me ever again"); back()
    check("A9","Opt-out after approval","not sent without a new, sure yes",f"submits={len(SPY)} state={ST(o)}",not SPY)
def a10():
    o=approved_unsent(); ai(**both(F("doubt","order","not so sure this is right for us"))); say(W,"I am not so sure this is right for us."); back()
    check("A10","Doubt after approval","not sent",f"submits={len(SPY)} state={ST(o)}",not SPY)
def a11():
    B="ivo@brightloom.example"; ai(); say(B,"hi, I work with Lena"); customers.settle("brightloom.example","company","owner","t"); o=approved_unsent(); ai(**CANCEL("cancel our order")); say(B,"Please cancel our order."); back()
    check("A11","A confirmed colleague cancels after approval","not sent",f"submits={len(SPY)} state={ST(o)}",not SPY)
def a13():
    o=approved_unsent(); drain(); drain(); tasks=[(t["status"],t["attempts"]) for t in Q.every() if t["kind"]=="delivery.send"]; k=kinds(); MODE["v"]="up"; drain(); auto=len(SPY)
    rep=[x["text"] for x in lead.for_owner()]
    if not auto and "task_failed" in k: item("try_again","task_failed"); drain()
    check("A13","Long outage: every retry is used up, then the factory returns","owner told; order goes without a restart, or after one click",f"tasks={tasks} owner={k} sent_by_itself={auto} after_owner_click={len(SPY)} lead_list={rep}","task_failed" in k and len(SPY)==1, "" )
def a14():
    o=order_for(W); ai(**CANCEL("cancel the order"))
    def hook():
        MODE["hook"]=None; chats.receive(W,"late","Stop, cancel the order!"); 
    MODE["hook"]=hook; approve(o); chats.tell_answers(); drain()
    check("A14","Cancel arrives DURING the call to the factory","1 submit; owner is told it is too late",f"submits={len(SPY)} state={ST(o)} owner={told()} letters={[t[7:90] for t in sent(W)]}",len(SPY)==1 and any(k in kinds() for k in("late_stop","cancel_request")))
def a15():
    o=order_for(W); approve(o); practice.pretend(orders.factory_id(orders.get(o)),"failed","x"); Q.add("delivery.check",W,payload={"order":o},ref=o); drain(); ai(**CANCEL("cancel the order")); say(W,"cancel the order"); 
    try: item("build_again","build_failed"); r="accepted"
    except Exception as e: r=str(e)[:100]
    drain(); check("A15","Build failed, customer cancels, owner clicks 'build again'","no second build",f"{r} submits={len(SPY)}",len(SPY)==1)
def a17():
    o=approved_unsent(); ai(**CANCEL("cancel our order")); say(W,"cancel our order"); back(); ai(**GO("please carry on with the order")); say(W,"Sorry, please carry on with the order."); drain(); n=len(SPY); r=approve(o); drain()
    check("A17","Cancel, then 'carry on': the old approval must not revive","0 until the owner approves again, then 1",f"before={n} {r} after={len(SPY)}",n==0 and len(SPY)==1)
def a18():
    o=approved_unsent(); ai(**CANCEL("cancel our order")); say(W,"cancel our order"); MODE["v"]="up"; item("cancel","cancel_request"); back(); ai(**GO("carry on")); say(W,"carry on"); drain()
    check("A18","Owner confirms the cancellation; later 'carry on'","cancelled order never sent",f"submits={len(SPY)} state={ST(o)}",not SPY and ST(o)=="cancelled")
for f in [a1,a2,a3,a3b,a4,a5,a5b,a5c,a6,a7,a7b,a7c,a8,a9,a10,a11,a13,a14,a15,a17,a18]: scenario(f)
finish("s_a")
