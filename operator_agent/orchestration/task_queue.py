"""The work list. It is in the database, so it survives a restart.

pending -> running -> completed, or back to pending with a pause (retry), or failed after the last try.
- The same work is never waiting twice (dedupe).
- One lane = one company, or one part of the team. Two tasks in one lane never run at the same time. The database itself refuses it.
- A running task belongs to one worker, with a secret token and a time limit. A worker that lost its task cannot finish it.
"""
import json
import os
import time
import uuid

from operator_agent.graph import routing
from operator_agent.persistence import customers, database as db

LEASE = 120   # seconds. The worker renews it while it works
PAUSES = (5, 30, 120, 600)  # seconds before try 2, 3, 4, 5
LEAD_REST = 45  # seconds between two Lead runs, so that several events become one


class Stopped(Exception):
    """The stop switch is on: the task goes back to the list, and this try does not count."""


def _task(r):
    return {**r, "payload": json.loads(r["payload"]), "result": json.loads(r["result"]) if r["result"] else None} if r else None


def get(task_id):
    return _task(db.row("SELECT * FROM tasks WHERE id=?", task_id))


def every(status=None, last=100):
    return [_task(r) for r in db.rows("SELECT * FROM tasks WHERE (? IS NULL OR status=?) ORDER BY id DESC LIMIT ?", status, status, last)]


def add(kind, customer=None, lane=None, payload=None, why="", by="code", ref="", run_after=0, priority=None):
    """Returns the task id. If the same work is already waiting (or running, for work that must not be asked for twice), its id."""
    rule = routing.KINDS[kind]
    with db.tx():
        c = customers.ensure(customer) if customer else None
        lane = lane or (f"company:{c['company']}" if c else f"team:{rule['agent']}")
        dedupe = f"{kind}:{c['id'] if c else lane}:{ref}"
        have = db.row("SELECT id FROM tasks WHERE dedupe=? AND (status='pending' OR (status='running' AND ?))", dedupe, not rule.get("again"))
        if have:
            return have["id"]
        t = time.time()
        return db.run("INSERT INTO tasks (kind,agent,customer_id,lane,thread_id,payload,why,done_when,priority,dedupe,max_attempts,run_after,created_by,created,updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      kind, rule["agent"], c and c["id"], lane, c["thread_id"] if c else lane, json.dumps(payload or {}), why[:300], rule["done_when"], priority or rule["priority"], dedupe,
                      rule["tries"], run_after, by, t, t).lastrowid


def wake_lead(why):
    last = db.row("SELECT max(updated) AS at FROM tasks WHERE kind='lead.plan' AND status IN ('completed','running')")["at"] or 0
    return add("lead.plan", why=why, by="event", run_after=max(time.time() + 3, last + LEAD_REST))


def claim(worker, only=None):
    """Take the most important task whose lane is free. Returns None if there is nothing to do."""
    now = time.time()
    with db.tx():
        r = db.row("SELECT * FROM tasks t WHERE status='pending' AND run_after<=? AND (? IS NULL OR id=?) AND NOT EXISTS (SELECT 1 FROM tasks r WHERE r.status='running' AND r.lane=t.lane) "
                   "ORDER BY priority DESC, id LIMIT 1", now, only, only)
        if not r:
            return None
        db.run("UPDATE tasks SET status='running', attempts=attempts+1, worker=?, token=?, lease_until=?, updated=? WHERE id=?", worker, uuid.uuid4().hex, now + LEASE, now, r["id"])
        return get(r["id"])


def renew(task):
    return db.run("UPDATE tasks SET lease_until=? WHERE id=? AND token=? AND status='running'", time.time() + LEASE, task["id"], task["token"]).rowcount == 1


def _end(task, **new):
    new = {**new, "updated": time.time(), "token": None, "lease_until": None}
    return db.run(f"UPDATE tasks SET {', '.join(k + '=?' for k in new)} WHERE id=? AND token=? AND status='running'", *new.values(), task["id"], task["token"]).rowcount == 1


def complete(task, result):
    return _end(task, status="completed", result=json.dumps(result, ensure_ascii=False, default=str), error=None)


def give_back(task):
    """Nothing went wrong, it just could not run now. Someone may have asked for the same work meanwhile: then this one is finished."""
    with db.tx():
        if db.row("SELECT 1 AS x FROM tasks WHERE dedupe=? AND status='pending'", task["dedupe"]):
            return complete(task, {"status": "done", "summary": "the same work is waiting again"})
        return _end(task, status="pending", attempts=task["attempts"] - 1)


def fail(task, error):
    """Try again later, or give up after the last try. Returns the new status."""
    with db.tx():
        last = task["attempts"] >= task["max_attempts"]
        again = not last and not db.row("SELECT 1 AS x FROM tasks WHERE dedupe=? AND status='pending'", task["dedupe"])
        _end(task, status="pending" if again else "failed", error=str(error)[:500], run_after=time.time() + PAUSES[min(task["attempts"], len(PAUSES)) - 1])
        return "pending" if again else "failed" if last else "replaced"


def _alive(worker):
    try:
        os.kill(int(str(worker).split("-")[0]), 0)
        return True
    except (ValueError, ProcessLookupError):
        return False
    except PermissionError:
        return True


def recover():
    """Running tasks whose worker is gone go back to the list. A crash counts as a try, so a task that kills the app cannot do so for ever."""
    out = []
    for t in every("running"):
        if t["lease_until"] < time.time() or not _alive(t["worker"]):
            out.append((t["id"], fail(t, "the worker stopped in the middle")))
            db.run("UPDATE tasks SET run_after=0 WHERE id=? AND status='pending'", t["id"])
    return out
