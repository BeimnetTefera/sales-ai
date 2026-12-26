"""The app's own server and workers in their own process, scripted AI. argv: folder port delay [die point]. env FSIZE = the operating system refuses files bigger than this (a real write error)."""
import resource
from T import *
folder,port,delay=sys.argv[1],int(sys.argv[2]),float(sys.argv[3]); die=sys.argv[4] if len(sys.argv)>4 else ""
fresh(folder); no_lead(); M.NUMBERS["heartbeat_seconds"]=2; Q.PAUSES=(1,1,1,1); practice.submit_order,practice.order_status=REAL_SUBMIT,REAL_STATUS; flag=Path(folder)/"died"
def last(t): return t.split("THE NEWEST LETTER:")[-1]
def _r(t):
    m=re.findall(r"Please cancel our order\.|Never write to me again\.",t)
    return R(F("cancel_order","order",m[-1])) if m and "cancel" in m[-1] else R(F("stop_all_contact","our_messages",m[-1])) if m else QUESTION
def _f(t):
    m=re.findall(r"we need (\w+ CANARY\d\d)",last(t)); return FORM(BOX("need",m[-1],m[-1])) if m else FORM()
ai(delay,reader=_r,reviewer=_r,form=_f,writer=lambda t:"Thank you."); inner=model.ask
def ask(m,**k):
    with open(Path(folder)/"calls.jsonl","a") as f: f.write(json.dumps([kind(m[0]["content"]),sorted(set(re.findall(r"CANARY\d\d","\n".join(x["content"] for x in m))))])+"\n")
    return inner(m,**k)
model.ask=ask
def submit(**k):
    if (Path(folder)/"factory_down").exists(): raise RuntimeError("factory unreachable")
    with open(Path(folder)/"submits.jsonl","a") as f: f.write(json.dumps({**k,"t":time.time()})+"\n")
    return REAL_SUBMIT(**k)
practice.submit_order=submit
if die:
    rec=chats.receive
    def receive(who,mid,*a,**k):
        if mid=="die" and not flag.exists():
            if die=="before": flag.write_text("x"); os._exit(9)
            if die=="inside":
                with db.tx(): rec(who,mid,*a,**k); flag.write_text("x"); os._exit(9)
            r=rec(who,mid,*a,**k); flag.write_text("x"); os._exit(9)
        return rec(who,mid,*a,**k)
    chats.receive=receive
page.PORT=port; orders.resume(); companies.deliver(); chats.tell_answers(); M.start(); threading.Thread(target=doors.answer_unfinished,daemon=True).start()
if os.environ.get("FSIZE"): resource.setrlimit(resource.RLIMIT_FSIZE,(int(os.environ["FSIZE"]),)*2)
ThreadingHTTPServer(("127.0.0.1",port),page.Page).serve_forever()
