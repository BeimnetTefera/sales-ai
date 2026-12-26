"""The app's own server, workers, heartbeat and Lead with real AI in its own process. argv: folder port. Pauses are shorter, nothing else."""
from r3 import *
folder,port=sys.argv[1],int(sys.argv[2]); fresh(folder); research.DIRECTORY=Path("market3.yaml").resolve(); M.NUMBERS["heartbeat_seconds"]=2; M.NUMBERS["factory_check_seconds"]=3; Q.LEAD_REST=4; Q.PAUSES=(2,3,5,5); real(.25); inner=model.ask
def ask(m,**k):
    with open(folder+"/prompts.jsonl","a") as f: f.write(json.dumps([kind(m[0]["content"]),"\n".join(x["content"] for x in m)])+"\n")
    return inner(m,**k)
model.ask=ask
def submit(**k):
    if (Path(folder)/"factory_down").exists(): raise RuntimeError("factory unreachable")
    with open(folder+"/submits.jsonl","a") as f: f.write(json.dumps({**k,"t":time.time()})+"\n")
    return REAL_SUBMIT(**k)
practice.submit_order=submit; practice.order_status=REAL_STATUS
page.PORT=port; orders.resume(); companies.deliver(); chats.tell_answers(); M.start(); threading.Thread(target=doors.answer_unfinished,daemon=True).start(); ThreadingHTTPServer(("127.0.0.1",port),page.Page).serve_forever()
