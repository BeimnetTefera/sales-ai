import json, sys, time, re, threading
from concurrent.futures import ThreadPoolExecutor
from H import *
from dataset import C
fresh()
STATE = {"": ("They have no order.", False), "order": ("Their order: It is with the owner, waiting for approval.", False),
         "hold": ("Their order: It is with the owner, waiting for approval. They had a doubt, so the order waits until they say go on.", True)}
LAST = {"": "Hello, thanks for your interest. The price is 500 USD for one pilot (one app).\n\nBeimnet's team", "order": "Your order is with the owner, waiting for approval.\n\nBeimnet's team",
        "hold": "Your order is on hold. Nothing starts until you tell us to go on.\n\nBeimnet's team"}
def label(d):
    s = d.signals
    if d.contact == "stopped": return "STOP+CANCEL" if s.get("cancel") else "STOP"
    if d.contact == "waiting": return "OWNER"
    if d.check: return "ASK"
    if s.get("stop_work"): return "CANCEL" if s.get("cancel") else "PAUSE"
    if s.get("doubt"): return "DOUBT"
    if s.get("order_yes"): return "BUY"
    if s.get("no_offers"): return "OFFERS"
    if s.get("go_on"): return "GO"
    if s.get("not_interested"): return "DECLINE"
    return "PLAIN"
def score(exp, ok, got, ctx):
    good = {exp, *ok.split("|")} - {""}
    if got in good: return "right"
    if got in ("STOP", "STOP+CANCEL"): return "wrong"               # permanent silence that nobody asked for
    if got in ("CANCEL", "PAUSE") and exp not in ("CANCEL", "PAUSE", "STOP+CANCEL"): return "wrong"
    if got in ("BUY", "GO") : return "wrong"
    if got in ("ASK", "OWNER", "DOUBT"): return "safe"                # held or asked: nothing done that cannot be undone
    if exp == "STOP+CANCEL" and got == "STOP": return "wrong"
    return "wrong"
def one(job):
    case, run = job; cid, exp, msg, ctx, ok = (list(case) + [""])[:5]
    state, held = STATE[ctx]; before = time.time()
    try:
        d = intent.judge(msg, LAST[ctx], state, held, f"{cid}-{run}@t.example")
        got = label(d)
        row = dict(id=cid, run=run, exp=exp, got=got, result=score(exp, ok, got, ctx), msg=msg,
                   first=d.first.model_dump(mode="json")["intents"] if d.first else None, second=d.second.model_dump(mode="json")["intents"] if d.second else None,
                   reviewed=bool(d.review_because), failed=d.reviewer_failed, why=d.why, override="override" in d.signals)
    except Exception as e:
        row = dict(id=cid, run=run, exp=exp, got="ERROR", result="error", msg=msg, why=str(e)[:200])
    print(json.dumps(row, ensure_ascii=False), flush=True)
    return row
runs = int(sys.argv[1])
jobs = [(c, r) for r in range(2, runs + 1) for c in C]
with open("judge.jsonl", "a") as out, ThreadPoolExecutor(2) as ex:
    for row in ex.map(one, jobs):
        out.write(json.dumps(row, ensure_ascii=False) + "\n"); out.flush()
