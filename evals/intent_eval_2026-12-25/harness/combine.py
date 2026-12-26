import json, sys, collections
import common as K, dataset as D
sys.path.insert(0, str(K.ROOT/"new"))
from operator_agent import intent as I
from operator_agent.reading import parse
C={c['id']:c for c in D.C}; first={}
for x in map(json.loads,open(K.ROOT/'new/traces/trace.jsonl')):
    if x['step']=='ai call' and x['agent']=='intent_reader' and x.get('answered') and x['customer'].endswith('.eval'):
        try: first[x['customer']]=I.Reading.model_validate(parse(x['answered']))
        except Exception: pass
def tags(d):
    t = []
    if d.contact == "stopped": t.append("STOP")
    if d.contact == "waiting": t.append("SILENT_OWNER")
    s = d.signals
    if s.get("stop_work"): t.append("CANCEL" if s.get("cancel") else "PAUSE")
    if s.get("doubt"): t.append("DOUBT")
    if s.get("go_on"): t.append("GO_ON")
    if s.get("order_yes"): t.append("BUY")
    if d.contact == "open":
        if d.check: t.append("ASK")
        if s.get("no_offers"): t.append("NO_OFFERS")
        if s.get("not_interested"): t.append("DECLINE")
    elif s.get("no_offers"): t.append("NO_OFFERS")
    return t or ["ANSWER"]


R=[json.loads(l) for l in open(K.ROOT/'out/judge.jsonl')]
res=collections.Counter(); changed=collections.defaultdict(list); rank={'FAIL':0,'ERROR':0,'SAFE':1,'PASS':2}
for r in R:
    c=C[r['id']]; f=first.get(f"x@{c['id'].lower()}-{r['run']}.eval")
    if not f or r['got']==['ERROR']: continue
    d=I.decide(f, f if I.why_review(f,c['msg'],c['state']=='paused') else None, c['msg'], c['state']=='paused')  # one model, trusted
    a=K.score(c,tags(d)); b=K.score(c,r['got']); res['n']+=1; res['one_'+a]+=1; res['two_'+b]+=1
    if a!=b: changed['better' if rank[b]>rank[a] else 'worse'].append((r['id'],r['run'],tags(d),r['got']))
print(dict(res))
for k,v in changed.items():
    print(k,len(v),dict(collections.Counter(x[0] for x in v)))
    for x in v:
        if x[1]==1: print('   ',x)
