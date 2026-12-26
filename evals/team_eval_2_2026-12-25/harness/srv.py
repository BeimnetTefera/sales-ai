"""The app's own server + workers, scripted AI. argv: folder port delay [die_at]. env FAIL=share of AI calls that fail"""
import random
from T import *
from http.server import ThreadingHTTPServer
folder,port,delay=sys.argv[1],int(sys.argv[2]),float(sys.argv[3]); die=sys.argv[4] if len(sys.argv)>4 else ""
fresh(folder); enforcement.RULES["team_works_alone"]=False; M.NUMBERS["heartbeat_seconds"]=2; fail=float(os.environ.get("FAIL","0"))
practice.submit_order,practice.order_status=REAL_SUBMIT,REAL_STATUS
_r=lambda t: R(F("cancel_order","order","Cancel our order")) if "Cancel our order!" in t else QUESTION
ai(delay,reader=_r,reviewer=_r,writer=lambda t:"Thank you.\nCUSTOMER SAID: Our word is "+(re.findall(r"CANARY\d\d",t) or ["none"])[-1]); inner=model.ask
def ask(m,**k):
    with open(Path(folder)/"calls.jsonl","a") as f: f.write(json.dumps([kind(m[0]["content"]),sorted(set(re.findall(r"CANARY\d\d","\n".join(x["content"] for x in m))))])+"\n")
    if random.random()<fail: time.sleep(delay); raise RuntimeError("model busy")
    return inner(m,**k)
model.ask=ask
flag=Path(folder)/"died"
def log(**k):
    with open(Path(folder)/"submits.jsonl","a") as f: f.write(json.dumps(k)+"\n")
def submit(**k):
    log(order=k["order_id"],pid=os.getpid())
    if die=="before_factory" and not flag.exists(): flag.write_text("x"); os._exit(9)
    r=REAL_SUBMIT(**k)
    if die=="after_factory" and not flag.exists(): flag.write_text("x"); os._exit(9)
    time.sleep(delay); return r
practice.submit_order=submit
Q.PAUSES=(1,1,2,2)
page.PORT=port; orders.resume(); companies.deliver(); chats.tell_answers(); M.start(); threading.Thread(target=doors.answer_unfinished,daemon=True).start()
ThreadingHTTPServer(("127.0.0.1",port),page.Page).serve_forever()
