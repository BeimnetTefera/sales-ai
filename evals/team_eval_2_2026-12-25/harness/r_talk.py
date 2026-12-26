from r_common import *
from data_intent import H
from concurrent.futures import ThreadPoolExecutor
run=sys.argv[1]; fresh(); enforcement.RULES["team_works_alone"]=False; real()
def one(kv):
    name,(lines,buy)=kv; w=f"h{name[1]}@talk{name[1]}{run}.example"; rows=[]
    for i,l in enumerate(lines):
        r=say(w,l,f"{name[:2]}-{i}"); t=sent(w)[-1] if sent(w) else ""; rows.append((l,t if r.get("reply") else f"(no reply) {r}"))
    intents=[e["data"].get("intents") for e in events.of(w,99) if e["name"]=="INTENT_CLASSIFIED"]
    return dict(name=name,run=run,talk=rows,intents=intents,orders=[(o["state"],o["wants"]) for o in orders.every() if o["customer"]==w],order_right=bool([o for o in orders.every() if o["customer"]==w])==bool(buy))
with ThreadPoolExecutor(3) as ex: out=list(ex.map(one,H.items()))
json.dump(out,open(f"r_talk_{run}.json","w"),indent=1,ensure_ascii=False); print(run,[ (o["name"][:2],o["order_right"]) for o in out],stats())
