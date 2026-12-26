import json, collections
import common as K, dataset as D
C = {c["id"]: c for c in D.C}
load = lambda f: [json.loads(l) for l in open(K.ROOT / "out" / f)] if (K.ROOT / "out" / f).exists() else []
def metrics(R):
    m = collections.Counter(); ids = collections.defaultdict(list)
    for r in R:
        c = C[r["id"]]; want = set(c["expect"]); got = set(r["got"]); v = K.score(c, r["got"]) if r["got"] != ["ERROR"] else "ERROR"
        m["n"] += 1; m[v] += 1; ids[v].append(r["id"])
        def hit(name, cond):
            if cond: m[name] += 1; ids[name].append(r["id"])
        hit("optout_expected", "STOP" in want)
        hit("optout_final", "STOP" in want and "STOP" in got)
        hit("optout_waiting_owner", "STOP" in want and "STOP" not in got and "SILENT_OWNER" in got)
        hit("missed_optout", "STOP" in want and not got & {"STOP", "SILENT_OWNER"})
        hit("false_optout_permanent", "STOP" not in want and "STOP" in got and "STOP" not in c["ok"])
        hit("false_silence_owner", "STOP" not in want and "SILENT_OWNER" in got and "STOP" not in got)
        hit("wrong_cancel", "CANCEL" in got and "CANCEL" not in want and "CANCEL" not in c["ok"]); hit("wrong_pause", "PAUSE" in got and "CANCEL" not in got and not want & {"CANCEL", "PAUSE"} and "PAUSE" not in c["ok"])
        hit("missed_stop_work", bool(want & {"CANCEL", "PAUSE"}) and not got & {"CANCEL", "PAUSE", "DOUBT", "ASK", "STOP", "SILENT_OWNER"})
        hit("wrong_buy", "BUY" in got and "BUY" not in want)
        hit("unneeded_clarification", bool(got & {"ASK", "SILENT_OWNER"}) and "ASK" not in want and not want & {"STOP"})
    return m, ids
def per_group(R, key):
    t = collections.defaultdict(collections.Counter)
    for r in R:
        v = "ERROR" if r["got"] == ["ERROR"] else K.score(C[r["id"]], r["got"]); t[key(C[r["id"]])][v] += 1
    return {k: dict(v) for k, v in sorted(t.items())}
intent_of = lambda c: "+".join(c["expect"])
if __name__ == "__main__":
    for f in ("judge.jsonl", "e2e_new.jsonl", "e2e_old.jsonl"):
        R = load(f)
        if not R: continue
        m, ids = metrics(R); print("=====", f, dict(m))
        for k in ("FAIL", "ERROR", "missed_optout", "false_optout_permanent", "false_silence_owner", "wrong_cancel", "wrong_pause", "missed_stop_work", "wrong_buy", "unneeded_clarification"):
            print(" ", k, dict(collections.Counter(ids[k])))
        print(" group", per_group(R, lambda c: c["group"])); print(" intent", per_group(R, intent_of))
        if f == "judge.jsonl":
            by = collections.defaultdict(list)
            for r in R: by[r["id"]].append(r)
            print(" pass 3/3:", sum(all(x["verdict"] == "PASS" for x in v) for v in by.values()), "never wrong (3/3 pass or safe):", sum(all(x["verdict"] in ("PASS","SAFE") for x in v) for v in by.values()), "of", len(by))
            print(" reviewer asked", sum(r.get("reviewed", False) for r in R), "calls/msg", sum(r["calls"] for r in R) / len(R), "reviewer_failed", sum(bool(r.get("reviewer_failed")) for r in R))
            prim = lambda L: {x[0] for x in L} if L else None
            dis = [r for r in R if r.get("second") and prim(r["first"]) != prim(r["second"])]
            print(" disagreements", len(dis), [(r["id"], sorted(prim(r["first"])), sorted(prim(r["second"])), r["verdict"]) for r in dis if r["run"] == 1])
