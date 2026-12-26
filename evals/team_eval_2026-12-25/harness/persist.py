import json, os, shutil, subprocess, sys, time, tempfile
from pathlib import Path
from H import *
if len(sys.argv) > 2:   # second process = a new session on the same records
    fresh(sys.argv[2]); seen = []
    ai(writer=lambda t: seen.append(t) or "Hello again.")
    say("kim@kilo.example", "What did I tell you about our refunds?")
    print(json.dumps({"told_in_prompt": any("14 days" in t for t in seen), "history": len(chats.everything("kim@kilo.example")), "orders": [(o["id"], o["state"]) for o in orders.every()],
                      "id": customers.find("kim@kilo.example")["id"], "other_in_prompt": any("LIMA-ONLY" in t for t in seen)})); sys.exit()
def m1():
    d = fresh(); ai(writer="Noted.\nCUSTOMER SAID: Refunds are allowed for 14 days."); say("kim@kilo.example", "Our refunds are allowed for 14 days.")
    ai(writer="Noted.\nCUSTOMER SAID: The LIMA-ONLY rule."); say("lee@lima.example", "LIMA-ONLY rule"); order_waiting("kim@kilo.example")
    out = json.loads(subprocess.run([sys.executable, "persist.py", "second", str(db.FILE.parent)], capture_output=True, text=True).stdout.strip().splitlines()[-1])
    check("P1", "persistence", "A new process remembers facts, chat, order and ID; no other customer's facts", "all kept", out, out["told_in_prompt"] and out["history"] == 4 and out["orders"] == [["P1", "waiting"]] and not out["other_in_prompt"])
def m2():
    ai(**buy("we want it")); A = "nora@pedalandpost.example"; say(A, "Hi, what do you sell?"); o = order_waiting(A); approve(o["id"]); chats.tell_answers()
    kinds = [e["kind"] for e in events.since(0)]
    try: db.run("DELETE FROM events"); hard = "deleted"
    except Exception as e: hard = "refused"
    check("P2", "persistence", "History keeps the order's life and cannot be deleted", "waiting/approved/placed, append-only", f"{[k for k in kinds if 'order' in k]} delete={hard}", all(k in kinds for k in ("order waiting","order approved","order placed")) and hard == "refused")
    msg = [k for k in kinds if "message" in k or "reply" in k or k == "letter sent"]
    check("P3", "persistence", "History records that a customer wrote and that we replied", "both recorded", f"kinds={sorted(set(kinds))}", bool(msg))
def m3():
    src = APP.parents[0] / "oldvar"
    d = fresh(); shutil.copytree(src, d, dirs_exist_ok=True)
    old = json.loads((src / "chats.json").read_text()); ai()
    n_msgs = sum(len(c.get("now", [])) + sum(len(x) for x in c.get("old", [])) for c in old.values())
    new = sum(len(chats.everything(w)) for w in old); stop_old = [w for w, c in old.items() if c.get("stopped") or c.get("contact_held")]
    stop_new = [w for w in old if permissions.closed(w)]
    orders_old = len(json.loads((src / "orders.json").read_text())) if (src / "orders.json").exists() else 0
    check("P4", "persistence", "The project's own old JSON records come into the database", "same messages, orders, closed contacts", f"customers={len(old)} msgs {n_msgs}->{new} orders {orders_old}->{len(orders.every())} closed {len(stop_old)}->{len(stop_new)}", new == n_msgs and len(orders.every()) == orders_old and set(stop_old) == set(stop_new))
for f in (m1, m2, m3): scenario(f)
json.dump(RESULTS, open("persist.json", "w"), indent=1)
