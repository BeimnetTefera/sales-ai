import subprocess
from T import *
def start(d,p,delay=.02,die="",**env):
    s=subprocess.Popen([sys.executable,"-W","ignore","srv3.py",d,str(p),str(delay),die],stdout=open(d+"/out","a"),stderr=open(d+"/err","a"),env={**os.environ,**env})
    for _ in range(400):
        try: http("/held",port=p,t=2); return s
        except Exception: time.sleep(.1)
    raise RuntimeError("no start "+open(d+"/err").read()[-400:])
def newdir(): return tempfile.mkdtemp(prefix="v_")
def kill(s): s.kill(); s.wait()
def psay(p,who,text,mid):
    try: return http("/say",{"customer":who,"message":text,"message_id":mid},port=p)
    except Exception as e: return ("no answer",type(e).__name__)
def idle(d,secs=25):
    end=time.time()+secs
    while time.time()<end:
        fresh(d)
        if not [c for c in customers.every() if chats.waiting(c["email"]) and not chats.silent_because(c["email"])] and not [t for t in Q.every() if t["status"] in("running","pending") and t["kind"]!="lead.plan" and t["run_after"]<time.time()+5]: return True
        time.sleep(.4)
    return False
def subs(d): return [json.loads(l) for l in open(d+"/submits.jsonl")] if os.path.exists(d+"/submits.jsonl") else []
def copies(who,text): return sum(m["text"]==text for m in chats.everything(who))
