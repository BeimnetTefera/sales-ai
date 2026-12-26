import json, sys, time, threading
from concurrent.futures import ThreadPoolExecutor
import common as K, dataset
sys.path.insert(0, str(K.ROOT / "new"))
from operator_agent import intent as I, model, trace
model.WEEK2_ENV = K.ENV
RUNS = int(sys.argv[1]); OUT = K.ROOT / "out" / sys.argv[2]; only = sys.argv[3:] 
lock = threading.Lock()
done = {(r["id"], r["run"]) for r in map(json.loads, OUT.read_text().splitlines())} if OUT.exists() else set()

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

def one(job):
    c, run = job
    if (c["id"], run) in done: return
    who = f"x@{c['id'].lower()}-{run}.eval"
    t0 = time.time(); row = {"id": c["id"], "run": run}
    try:
        d = I.judge(c["msg"], K.LAST[c["state"]], K.STATE[c["state"]], c["state"] == "paused", who)
        got = tags(d)
        dump = lambda r: r and [[f.intent.value, f.target, f.confidence, f.ambiguous, f.evidence] for f in r.intents]
        row.update(first=dump(d.first), second=dump(d.second), reviewed=bool(d.review_because), review_because=d.review_because,
                   reviewer_failed=d.reviewer_failed, contact=d.contact, signals=d.signals, why=d.why, got=got, verdict=K.score(c, got))
    except Exception as e:
        row.update(error=str(e)[:300], got=["ERROR"], verdict="ERROR")
    calls = [x for x in map(json.loads, trace.FILE.read_text().splitlines()) if x["customer"] == who and x["step"] == "ai call"]
    row.update(calls=len(calls), models=[[x["agent"], x.get("model", "FAILED"), bool(x.get("first_tries_failed"))] for x in calls], secs=round(time.time() - t0, 1))
    with lock:
        OUT.open("a").write(json.dumps(row, ensure_ascii=False) + "\n")
        print(c["id"], run, row["verdict"], row["got"], flush=True)
    time.sleep(2)

jobs = [(c, r) for r in range(1, RUNS + 1) for c in dataset.C if not only or c["id"] in only]
with ThreadPoolExecutor(2) as p: list(p.map(one, jobs))
