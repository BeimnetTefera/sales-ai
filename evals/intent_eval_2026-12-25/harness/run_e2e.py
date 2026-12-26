"""Every message goes through the running app's HTTP interface. Outcome is read from the app's own records. usage: run_e2e.py new|old PORT out.jsonl [ids]"""
import json, sys, time, urllib.request, urllib.error
import common as K, dataset
V, PORT, OUT = sys.argv[1], int(sys.argv[2]), K.ROOT / "out" / sys.argv[3]
only = sys.argv[4:]
sys.path.insert(0, str(K.ROOT / V))
from operator_agent import chats as C, companies as Co, orders as O, trace
CHECKS = getattr(Co, "CHECKS", {"work": "go on, wait, or stop?", "letter": "Which one should we follow?"})
P = "delivery-harness"
done = {r["id"] for r in map(json.loads, OUT.read_text().splitlines())} if OUT.exists() else set()

def setup(who, state):
    C.add(who, {"from": "sales", "text": K.LAST[state] + "\n\nBeimnet's team"})
    if state in ("waiting", "placed", "paused"):
        O.place(who, P, "an app that handles refund requests")
    if state == "placed":
        O.decide(O.current(who, P)["id"], True)
    if state == "paused":
        c = Co.get(who); c["people"] = [who]; c["paused"] = {"by": who, "quote": "please pause", "at": time.time()}; Co._save(who, c)

def say(who, text, mid):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/say", data=json.dumps({"customer": who, "message": text, "message_id": mid}).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())

for c in dataset.C:
    if c["id"] in done or (only and c["id"] not in only): continue
    who = f"x@{c['id'].lower()}-{V}{int(time.time())}.eval"
    setup(who, c["state"])
    before, ob = Co.get(who), O.current(who, P)
    t0 = time.time(); code, res = say(who, c["msg"], f"{c['id']}-{int(t0)}"); secs = round(time.time() - t0, 1)
    after, oa = Co.get(who), O.current(who, P)
    lines = [x for x in map(json.loads, trace.FILE.read_text().splitlines()) if x["customer"] == who]
    calls = [x for x in lines if x["step"] == "ai call"]
    decided = next((x for x in lines[::-1] if x["step"] == "intent decided"), None)
    form = next((x for x in lines[::-1] if x["step"] == "form filled"), None)
    reply = res.get("reply", "")
    got = []
    if code != 200: got = ["ERROR"]
    else:
        stopped, held = C.stopped(who), bool(getattr(C, "contact_held", lambda w: None)(who))
        if stopped: got.append("STOP")
        if held: got.append("SILENT_OWNER")
        if getattr(C, "no_offers", lambda w: False)(who): got.append("NO_OFFERS")
        sig = (decided or {}).get("action") or ((form or {}).get("did") or {}).get("signals") or {}
        if after["paused"] and not before["paused"]: got.append("CANCEL" if after["paused"].get("cancel") else "PAUSE")
        if before["paused"] and not after["paused"]: got.append("GO_ON")
        if after.get("doubt") and not before.get("doubt") and not sig.get("check"): got.append("DOUBT")
        if sig.get("order_yes"): got.append("BUY")
        if any(q in reply for k, q in CHECKS.items() if not (k == "go_on" and after["paused"] and sig.get("check") != "go_on")): got.append("ASK")
        if sig.get("not_interested"): got.append("DECLINE")
    got = got or ["ANSWER"]
    row = dict(id=c["id"], got=got, verdict="ERROR" if got == ["ERROR"] else K.score(c, got), code=code, error=res.get("error"), reply=reply, waiting_for_owner=res.get("waiting_for_owner"),
               first=decided and decided.get("first"), second=decided and decided.get("second"), why=decided and decided.get("why"),
               old_signals=None if decided else ((form or {}).get("did") or {}).get("signals"), stopped=C.stopped(who), paused=bool(after["paused"]),
               doubt=bool(after.get("doubt")), order_new=bool(oa and not ob), owner_blocked=Co.blocked(who, deciding=True),
               refused=[x for x in lines if x["step"] in ("signal refused",)], calls=len(calls),
               models=[[x["agent"], x.get("model", "FAILED")] for x in calls], checker_calls="not in trace", secs=secs)
    OUT.open("a").write(json.dumps(row, ensure_ascii=False) + "\n")
    print(c["id"], row["verdict"], got, f"calls={len(calls)} {secs}s", flush=True)
    time.sleep(3)
