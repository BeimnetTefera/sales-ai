"""Runs the tasks: a few workers for all customers together, retries, and a heartbeat that looks if something needs work."""
import os
import threading
import time
import traceback
import uuid

from operator_agent import steps
from operator_agent.orchestration import events, task_queue as queue
from operator_agent.persistence import chats, checkpointer, customers, database as db
from operator_agent.policies import enforcement, inbox, permissions

NUMBERS = enforcement.NUMBERS
ME = f"{os.getpid()}-{uuid.uuid4().hex[:6]}"
_slots = threading.BoundedSemaphore(NUMBERS["workers"])
_running, _guard, _keeper = {}, threading.Lock(), None


def _keep_leases():
    while True:
        time.sleep(queue.LEASE / 4)
        for t in list(_running.values()):
            queue.renew(t)


def _hold_lease(task):
    global _keeper
    with _guard:
        _running[task["id"]] = task
        if not _keeper:
            _keeper = threading.Thread(target=_keep_leases, daemon=True)
            _keeper.start()


def _go(task):
    """One run of the graph. If a crash or an error stopped this same task before, go on from the saved step."""
    from operator_agent.agents.conversation.workflow import KeepsChanging
    from operator_agent.graph.main_graph import graph
    g, saver, cfg = graph(), checkpointer.saver(), {"configurable": {"thread_id": task["thread_id"]}, "recursion_limit": 60}
    saved = g.get_state(cfg)
    try:
        if saved.next and saved.values.get("task", {}).get("id") == task["id"]:
            out = g.invoke(None, cfg, durability="sync")
        else:
            saver.delete_thread(task["thread_id"])
            out = g.invoke({"task": {k: task[k] for k in ("id", "kind", "agent", "customer_id", "lane", "payload", "why")}}, cfg, durability="sync")
    except KeepsChanging:
        saver.delete_thread(task["thread_id"])
        raise
    saver.delete_thread(task["thread_id"])  # finished: everything that matters is in business.db
    return out["result"]


def _execute(task):
    """Returns the result, or raises after the task is back on the list or failed."""
    who = (customers.by_id(task["customer_id"]) or {}).get("email")
    _hold_lease(task)
    try:
        if who:
            with chats.turn(who):
                done = _go(task)
        else:
            done = _go(task)
        if not queue.complete(task, done):
            events.record("late result", "code", task["customer_id"], task["id"], why="another worker has this task now")
        return done
    except queue.Stopped:
        queue.give_back(task)
        raise
    except enforcement.NotAllowed as no:  # a rule, not a fault: trying again cannot help
        done = {"status": "nothing_to_do", "summary": f"not allowed: {no}", "data": {"reply": "", "not_allowed": str(no)}, "ask_owner": None}
        queue.complete(task, done)
        events.record("task done", task["agent"], task["customer_id"], task["id"], kind=task["kind"], status="not allowed", summary=str(no))
        return done
    except Exception as err:
        now = queue.fail(task, err)
        steps.show(who or task["agent"], "task", f"{task['kind']} try {task['attempts']} failed: {str(err)[:150]} -> {now}")
        if now == "failed":
            _give_up(task, who, err)
        else:
            events.record("task will be tried again", "code", task["customer_id"], task["id"], kind=task["kind"], attempt=task["attempts"], error=str(err)[:200])
        raise
    except BaseException:  # the program is being closed: the next start goes on from the saved step
        queue.give_back(task)
        raise
    finally:
        _running.pop(task["id"], None)


def _give_up(task, who, err):
    """The last try failed. The owner sees it, and the Lead hears about it (not about its own failure: that would never end)."""
    new = inbox.add("task_failed", f"{task['agent']}: {task['kind']} did not work after {task['attempts']} tries.", str(err)[:300], who, task["dedupe"], task=task["id"])
    if new:
        events.record("task failed" if task["agent"] != "lead" else "lead failed", "code", task["customer_id"], task["id"], kind=task["kind"], error=str(err)[:200])


def run_now(task_id):
    """Run this one task here and wait for it. Returns its result, or None if another worker finished it."""
    db.run("UPDATE tasks SET run_after=0 WHERE id=? AND status='pending'", task_id)
    while True:
        with _slots:
            task = queue.claim(ME, only=task_id)
            if task:
                return _execute(task)
        t = queue.get(task_id)
        if t["status"] == "completed":
            return None
        if t["status"] == "failed":
            raise RuntimeError(t["error"])
        queue.recover()  # the worker that has it may be dead: do not wait for its lock to run out
        time.sleep(0.05)


def work_once():
    """One free worker takes one task. Returns True if there was something to do."""
    if db.setting("stopped"):
        return False
    with _slots:
        task = queue.claim(ME)
        if not task:
            return False
        try:
            _execute(task)
        except Exception:
            pass  # it is written down, and it is back on the list or with the owner
        return True


def pauses_over():
    """The day of a pause has come. It stopped counting by itself (permissions.rules). Here we send what waited for it, if nothing else keeps us silent."""
    from operator_agent.agents.conversation import companies
    from operator_agent.agents.conversation.intent import meaning
    for r in permissions.due():
        who = customers.by_id(r["customer_id"])["email"]
        with chats.turn(who), db.tx():
            permissions.end(who, [r["ref"]], f"the day has come: {r['until']}", by="code")
            for i in inbox.open_items("opt_out"):
                if i["customer"] == who and i["ref"] == r["ref"]:
                    inbox.close(i["id"], "the day has come", by="code")
            if permissions.closed(who):
                continue
            inbox.close_all("after_optout", who, "the day has come")
            if meaning.ready(who):
                queue.add("conversation.reply", who, why="their pause is over and a message waits", by="code")
            else:
                inbox.add("pause_over", r["text"] or "(their words were not kept)", f"They asked for no messages before {r['until']}. That day has come. Should we write to them now?", who, r["ref"], message_ids=r["message_ids"])
        companies.deliver(who)
        chats.tell_answers()


def heartbeat():
    """Looks if something needs work. Plain code, no AI, so an idle hour costs nothing."""
    from operator_agent.agents.delivery import orders
    from operator_agent.agents.outreach import outreach
    queue.recover()
    if db.setting("stopped"):
        return
    now = time.time()
    pauses_over()
    for who in chats.unfinished():  # saved while everything was stopped, or left by a crash. After the last try only a new message or the owner starts it again
        last = db.row("SELECT status FROM tasks WHERE kind='conversation.reply' AND customer_id=? AND created>=? ORDER BY id DESC", customers.find(who)["id"], max(m.get("at") or 0 for m in chats.waiting(who)))
        if not chats.silent_because(who) and not (last and last["status"] in ("failed", "completed")):
            queue.add("conversation.reply", who, why="a message is waiting", by="code")
    for o in orders.every():
        if o["unclear"] and o["state"] not in ("sending", "submitting"):
            if now - (o["checked"] or 0) >= NUMBERS["factory_check_seconds"]:
                queue.add("delivery.check", o["customer"], payload={"order": o["id"]}, ref=o["id"], why="we do not know if the factory has it")
        elif o["state"] in ("sending", "submitting") and (not o["factory_note"] or o["blocked"]):
            if o["blocked"] and orders.gate(o)[1] == o["blocked"]:
                continue  # still the same reason. The owner knows it
            queue.add("delivery.send", o["customer"], payload={"order": o["id"]}, ref=o["id"], why="approved, not at the factory yet")
        elif o["state"] == "placed" and o["factory_state"] not in ("live", "failed") and now - (o["checked"] or 0) >= NUMBERS["factory_check_seconds"]:
            queue.add("delivery.check", o["customer"], payload={"order": o["id"]}, ref=o["id"], why="time to ask the factory")
    if enforcement.RULES["team_works_alone"]:
        last = db.row("SELECT max(updated) AS at FROM tasks WHERE kind='lead.plan'")["at"] or 0
        due = [w for w in outreach.follow_ups_due() if w]
        if now - last > NUMBERS["lead_every_hours"] * 3600 or (due and now - last > 3600):
            queue.wake_lead("a follow-up is due" if due else "the daily look")


def start():
    """The workers and the heartbeat, as long as the program runs."""
    def loop(job, rest):
        while True:
            try:
                busy = job()
            except Exception:
                traceback.print_exc()
                busy = False
            if not busy:
                time.sleep(rest)
    queue.recover()
    for _ in range(NUMBERS["workers"]):
        threading.Thread(target=loop, args=(work_once, 1), daemon=True).start()
    threading.Thread(target=loop, args=(heartbeat, NUMBERS["heartbeat_seconds"]), daemon=True).start()
