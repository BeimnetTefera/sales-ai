from H import *
def g1():
    r = doors.arrive("factory_news", "x@y.example", "1", "hello")
    check("RT1", "routing", "Event through an unknown door: kept, no agent runs", "held, 0 AI calls", f"{r} held={len(doors.held())} calls={len(CALLS)}", r.get("held") and not CALLS and len(doors.held()) == 1)
def g2():
    customers.ensure("a@b.example")
    db.run("INSERT INTO tasks (kind,agent,lane,thread_id,dedupe,max_attempts,created_by,created,updated) VALUES ('steal.data','lead','l','t','d',1,'test',0,0)")
    M.work_once(); t = Q.every()[0]
    check("RT2", "routing", "A task of an unknown kind does not run", "failed, owner told", f"{t['status']} {t['error']} items={[i['kind'] for i in items()]}", t["status"] == "failed" and items("task_failed"))
def g3():
    try: enforcement.check("research", "write_reply"); a = "allowed"
    except Exception as e: a = "refused"
    try: enforcement.check("lead", "send_order"); b = "allowed"
    except Exception as e: b = "refused"
    check("RT3", "routing", "An agent cannot do another agent's action", "refused, refused", f"{a}, {b}", a == b == "refused")
for f in (g1, g2, g3): scenario(f)
import json; json.dump(RESULTS, open("route.json", "w"), indent=1)
