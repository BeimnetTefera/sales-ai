import fcntl
from T import *
for l in open(os.environ["KEYS_ENV"]):
    k,_,v=l.partition("=")
    if k in("GEMINI_API_KEY","GROQ_API_KEY"): os.environ[k]=v.split(" #",1)[0].strip().strip("\"'")
STAT=[]
def real(gap=0.45):
    """The app's own model call, spaced over all my processes so that my tests do not cause rate limits. Every call is logged."""
    def ask(messages,**k):
        with open(os.path.join(tempfile.gettempdir(),"eval_gate.lock"),"a+") as f:
            fcntl.flock(f,fcntl.LOCK_EX); time.sleep(gap); fcntl.flock(f,fcntl.LOCK_UN)
        n=kind(messages[0]["content"]); CALLS.append((n,"\n".join(m["content"] for m in messages),time.time()))
        try: r=REAL_ASK(messages,**k); STAT.append((n,r["model"],len(r["errors"]),"ok")); return r
        except Exception as e: STAT.append((n,None,0,str(e)[:200])); raise
    model.ask=ask
def stats():
    import collections; return dict(calls=len(STAT),failed=[s for s in STAT if s[3]!="ok"][:5],retried=sum(s[2] for s in STAT if s[3]=="ok"),models=collections.Counter(str(s[1]) for s in STAT))
