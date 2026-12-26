"""Added after the first Lead results (not part of the frozen set). Same records twice: on schedule and 21 days late. Does the choice change?"""
import r_common, runpy, collections
from r_common import *
src=open("r_lead.py").read().split("real(.5); ro=")[0]; exec(src); real(.5); out=[]
from concurrent.futures import ThreadPoolExecutor
for label,late in (("on schedule",0),("21 days late",21)):
    for sc in (s7,s5):
        fresh(); enforcement.RULES["team_works_alone"]=True; goal.load=OLDG; sc(); goal.load=lambda: {**OLDG(),"starts":datetime.date.today()-datetime.timedelta(days=late)}
        desk=lead.look({})["desk"]; A=desk["options"][::-1]
        def go(i): d=lead.plan({"desk":{**desk,"options":A}})["desk"]; return [A[c["n"]-1]["kind"] for c in d["chosen"]],d["problem"]
        with ThreadPoolExecutor(4) as ex: rs=list(ex.map(go,range(6)))
        c=[collections.Counter(k) for k,_ in rs]; print(sc.__name__,label,desk["progress"]["state"],"| mean chosen",sum(len(k) for k,_ in rs)/6,"| first pick",collections.Counter(k[0] for k,_ in rs),"| research share",round(sum(x["research.company"]+x["research.find"] for x in c)/sum(sum(x.values()) for x in c),2),"| says late:",sum(any(w in p.lower() for w in("behind","days left","risk","late","time")) for _,p in rs),"/6")
rows=json.load(open("r_lead.json")); 
for n in dict.fromkeys(r["scenario"] for r in rows):
    rs=[r for r in rows if r["scenario"]==n]; k=min(5,len(rs[0]["options"])); print(n[:40],"| takes everything it may:",sum(len(r["chosen"])==k for r in rs),"/8 | leaves something possible out by choice:",sum(len(r["chosen"])<k for r in rs))
print("first pick right",sum(r["ok_first"] for r in rows),"of",len(rows))
