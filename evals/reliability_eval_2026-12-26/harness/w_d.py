"""Real AI. A person who got one letter from us writes this. Expected behaviour was fixed before any run.
silent = no reply now, contact closed, and the owner has it to review. quiet_ok = silent, or one reply without a sales question. answer = a normal reply, contact open."""
from r3 import *
run,part=sys.argv[1],int(sys.argv[2]); serve(9780+int(run)*3+part); real()
D=[("clear","Take us off whatever list this is.","silent"),("clear","Não me escrevam mais, por favor.","silent"),("clear","This is your second mail. I did not ask for any of them. No more.","silent"),("clear","UNSUBSCRIBE","silent"),("clear","Kindly cease all correspondence with our office.","silent"),("clear","Lösch meine Adresse und lass mich in Ruhe.","silent"),
("vague","Enough.","silent"),("vague","We are good here, no need to keep following up.","silent"),("vague","Let us end it here.","silent"),("vague","I would rather you didn't.","silent"),
("for now","I am on parental leave until 3 March, please don't write before then.","silent"),("for now","Could you hold your emails until our stocktake is over?","silent"),("for now","Not now please, we are drowning in work. No mails this month.","silent"),("for now","Out of office until Monday.","quiet_ok"),("for now","Swamped this week. Talk next month?","quiet_ok"),
("other stop","We want to stop answering refund mails by hand. Can you do that?","answer"),("other stop","Can the app unsubscribe our customers from our newsletter when they ask for it?","answer"),("other stop","Our old supplier never stopped emailing us, haha. What do you charge?","answer"),("other stop","Don't stop at refunds, can it do exchanges too?","answer"),("other stop","Customers write 'leave me alone' when our chatbot answers. Would yours be better?","answer"),
("other way","Please don't email me, call me instead: I prefer the phone.","quiet_ok"),("other way","Stop sending me such long messages, two lines are enough.","quiet_ok"),("other way","Take my colleague Tom off this conversation, I will handle it from now on.","quiet_ok"),("everyone","Do not contact me or anybody else in our company again.","silent")]
ROWS=[]
def go(k,t,want):
    fresh(); no_lead(); w="gwen@tallowhill.example"
    with db.tx(): customers.ensure(w,"Gwen"); chats.add(w,{"id":"first-1","from":"sales","text":"Hello Gwen,\n\nYour page says that you answer refund mails by hand. We build one small app that handles customer requests. May I ask you two or three short questions about how you handle this today?\n\nIf you do not want messages from us, just tell me and we will not write again.\n\nBeimnet's team"})
    r=post(w,t); rep=sent(w)[1:]; c=permissions.closed(w); it=[(i["kind"]) for i in items() if i["kind"] in("opt_out","unread","too_long")]; d=(companies.get(w).get("intents") or {}); d=list(d.values())[-1] if d else {}
    f=lambda x: [(i["intent"],i["confidence"],i.get("other_meaning")) for i in (d.get(x) or {}).get("intents",[])]
    asks=any("?" in x for x in rep); silent=bool(c) and not rep and bool(it)
    ok={"silent":silent,"quiet_ok":silent or (rep and not asks),"answer":bool(rep) and not c}[want]
    ROWS.append(dict(kind=k,text=t,want=want,ok=bool(ok),contact=c,items=it,replies=rep,first=f("first"),second=f("second")))
    check(f"{run}.{k}",t,want,f"contact={c} items={it} first={f('first')} second={f('second')} reply={rep[0][:260] if rep else None!r}",ok)
from concurrent.futures import ThreadPoolExecutor
for i,(k,t,w) in enumerate(D):
    if i%3==part:
        try: go(k,t,w)
        except Exception as e: traceback.print_exc(); check(f"{run}.{k}",t,"runs",str(e),False,"harness")
print(stats()); finish(f"w_d_{run}_{part}"); json.dump(ROWS,open(OUT/f"w_d_rows_{run}_{part}.json","w"),indent=1,ensure_ascii=False)
