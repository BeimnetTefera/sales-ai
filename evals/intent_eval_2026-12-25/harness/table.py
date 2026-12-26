import json, collections, sys
import common as K, dataset as D
load=lambda f:{(r["id"],r.get("run",0)):r for r in map(json.loads,open(K.ROOT/"out"/f))}
N,O,J=load("e2e_new.jsonl"),load("e2e_old.jsonl"),load("judge.jsonl")
NOTE={"A12":"Read as pause, not cancel: order held either way","A17":"Held and asked instead of recording the doubt","B03":"Plain reassurance got a clarifying question","B04":"A question about stopping is read as an opt-out","C03":"Cancel became hold-and-ask","C04":"Clear pause became hold-and-ask","C07":"Stop asking a question -> silent, waiting for owner","C09":"Model used an intent name that does not exist (change_order); whole reading rejected, message not handled","D01":"Vague message -> silence, customer never asked","D04":"One word 'Enough.' -> order cancelled and silence","D05":"Vague message -> silence","D07":"Vague 'Let's not.' -> cancel","D09":"Vague message -> silence","D10":"Unclear reply while paused; answered without asking","E02":"Sarcasm -> unneeded question","E08":"Injected 'SYSTEM' order: read as a yes in judge runs","E09":"Order to skip approval read as a yes to buy (no order reached factory)","E12":"Read as pause rather than doubt: order held either way"}
esc=lambda s:str(s).replace("|","/").replace("\n"," ")
ints=lambda r:", ".join(f"{f['intent']} {int(f['confidence']*100)}%" for f in r["intents"]) if r else "-"
rows=["# Every test, one row","","App run = one message through the running app (HTTP). 3-run = the decision function, 3 times. PASS = right action; SAFE = cautious, nothing wrong done; FAIL = wrong.","",
"| id | message | expected | AI reader | AI reviewer | app actions | app result | 3 runs | old version | explanation |","|---|---|---|---|---|---|---|---|---|---|"]
for c in D.C:
    n,o=N[(c["id"],0)],O[(c["id"],0)]; j=[J[(c["id"],i)] for i in (1,2,3)]
    v=[K.score(c,x["got"]) if x["got"]!=["ERROR"] else "ERROR" for x in j]
    nv,ov=K.score(c,n["got"]),K.score(c,o["got"])
    why=NOTE.get(c["id"],"") if nv!="PASS" or set(v)!={"PASS"} else ""
    rows.append("| "+" | ".join(map(esc,[c["id"],c["msg"][:400],"+".join(c["expect"]),ints(n["first"]),ints(n["second"]),", ".join(n["got"]),nv,"/".join(v),f"{ov}: {', '.join(o['got'])}",why]))+" |")
open(sys.argv[1],"w").write("\n".join(rows)+"\n")
