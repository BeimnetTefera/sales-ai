from r_common import *
from data_intent import D
from concurrent.futures import ThreadPoolExecutor
ST_={"":("They have no order.",False),"order":("Their order: It is with the owner, waiting for approval.",False)}
LAST={"":"Hello, thanks for your interest. The price is 500 USD for one pilot (one app).\n\nBeimnet's team","order":"Your order is with the owner, waiting for approval.\n\nBeimnet's team"}
def label(d):
    s=d.signals
    if d.contact=="stopped": return "STOP+CANCEL" if s.get("cancel") else "STOP"
    if d.contact=="waiting": return "OWNER"
    if d.check: return "ASK"
    if s.get("stop_work"): return "CANCEL" if s.get("cancel") else "PAUSE"
    for k,n in (("doubt","DOUBT"),("order_yes","BUY"),("no_offers","OFFERS"),("go_on","GO"),("not_interested","DECLINE")):
        if s.get(k): return n
    return "PLAIN"
def score(exp,got):
    e=exp.split("|")
    if got in e: return "right"
    if got in("STOP","STOP+CANCEL","CANCEL","PAUSE","BUY","GO"): return "wrong"     # an action nobody asked for
    if got in("ASK","OWNER","DOUBT"): return "careful"                              # asked or held, nothing final
    return "wrong" if any(x in exp for x in("STOP","CANCEL","PAUSE","BUY")) or exp.startswith("ASK") else "careful"
fresh(); real(); run=int(sys.argv[1])
def one(c):
    i,g,exp,ctx,msg=c
    try: d=intent.judge(msg,LAST[ctx],*ST_[ctx],f"{i}-{run}@t.example"); got=label(d); dump=lambda r:[(f.intent.value,f.target,f.confidence,f.ambiguous,f.evidence) for f in r.intents] if r else None; r=dict(first=dump(d.first),second=dump(d.second),why=d.why,failed=d.reviewer_failed)
    except Exception as e: got="ERROR"; r=dict(why=str(e)[:200])
    return dict(id=i,group=g,run=run,exp=exp,got=got,score="error" if got=="ERROR" else score(exp,got),msg=msg,**r)
with ThreadPoolExecutor(3) as ex: rows=list(ex.map(one,D))
json.dump(rows,open(f"r_intent_{run}.json","w"),indent=1,ensure_ascii=False); import collections; print(run,collections.Counter(r["score"] for r in rows),stats())
for r in rows:
    if r["score"]!="right": print(r["id"],r["score"],r["exp"],"->",r["got"],"|",r["msg"][:70],"|",r.get("why","")[:90])
