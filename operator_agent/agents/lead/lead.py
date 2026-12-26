"""The Lead. It looks at the goal and at every customer, chooses what happens next, and tells the owner.

look -> plan -> assign -> tell_owner
Code collects the facts and writes two lists: work that is possible and allowed for the team, and what only the owner can decide. The AI judges the situation, chooses from
the lists, puts it in order and says why. Choosing nothing while work is possible is not accepted. So the Lead can never invent a task, a customer or a permission. If its AI fails, code takes the list in its normal order.
It sees states and numbers, never a customer's words: a letter cannot give the Lead an order.
"""
import time

from langgraph.graph import END, START, StateGraph

from operator_agent import trace
from operator_agent.agents import cards
from operator_agent.agents.conversation import companies
from operator_agent.agents.conversation.reading import parse
from operator_agent.agents.delivery import orders
from operator_agent.agents.lead import goal
from operator_agent.agents.outreach import outreach
from operator_agent.agents.research import research
from operator_agent.graph import routing
from operator_agent.graph.state import Work, result
from operator_agent.orchestration import events, task_queue
from operator_agent.persistence import chats, customers, database as db
from operator_agent.policies import enforcement, inbox, permissions, requests

CARD, NUMBERS = cards.load("lead"), enforcement.NUMBERS


def stage(who):
    """Where one customer is, from our records."""
    o, c = orders.current(who, "delivery-harness"), companies.get(who)
    if permissions.closed(who):
        return "no contact"
    if o:
        return f"order {o['state']}" + (f", factory: {o['factory_state']}" if o["factory_state"] else "")
    if c["paused"]:
        return "paused"
    if c.get("declined"):
        return "said no"
    if c.get("qualified"):
        return "qualified"
    talk = chats.everything(who)
    return "talking" if any(m["from"] == "customer" for m in talk) else "first letter sent" if talk else "researched"


def team():
    out = []
    for c in customers.every():
        boxes = companies.get(c["email"])["boxes"]
        out.append({"id": c["id"], "email": c["email"], "stage": stage(c["email"]), "answers": sum(b["state"] == "answered" for b in boxes.values()), "of": len(companies.BOXES),
                    "blocked": bool(companies.blocked(c["email"]))})
    return out


def _days(at):
    return int((time.time() - (at or time.time())) // 86400)


def _id(who):
    return customers.find(who)["id"]


def for_owner():
    """What only the owner can decide. The Lead may point at it, never decide it. The most urgent first."""
    out = []
    for o in orders.every():
        if o["state"] == "waiting":
            hold = orders.why_not(o)
            out.append({"kind": "owner.order", "ref": o["id"], "since": o["asked"], "text": f"order {o['id']} of {_id(o['customer'])} waits for the owner's approval, for {_days(o['asked'])} day(s)" + (", and something must be solved first" if hold else "")})
        elif o["state"] in ("sending", "submitting") and (o["blocked"] or o["factory_note"]):
            out.append({"kind": "owner.order", "ref": o["id"], "since": o["approved_at"], "text": f"order {o['id']} is approved but not at the factory: " + ("something stops it" if o["blocked"] else "the factory does not answer")})
    names = {"build_failed": "a factory build failed", "cancel_request": "a customer asks to cancel", "late_stop": "a stop came after the order was at the factory", "late_change": "a customer changed what they want after the order was at the factory", "too_long": "a very long message nobody has read",
             "unread": "a message our AI could not read", "after_optout": "someone wrote again after \"no more messages\"", "no_second_opinion": "a message that only one AI read", "first_letter": "a first letter waits for a yes",
             "silent_customer": "a customer went silent: remind them or not", "same_company": "several people share one email domain: one company or not", "task_failed": "a task failed for good", "order_rejected": "the factory refused an order",
             "pause_over": "the pause of a customer is over: write to them or not", "opt_out": "a customer wants no more messages, or may want none. We are silent: was it meant like that"}
    items = [i for i in inbox.open_items() if i["kind"] in names]
    for kind in names:
        for i in (x for x in items if x["kind"] == kind):
            out.append({"kind": f"owner.{kind}", "ref": str(i["id"]), "since": i["created"], "text": f"{names[kind]}{' (' + i['customer_id'] + ')' if i['customer_id'] else ''}, for {_days(i['created'])} day(s)"})
    for r in requests.every():
        if r["state"] == "waiting":
            out.append({"kind": "owner.price", "ref": r["id"], "since": r.get("at"), "text": f"a price question of {_id(r['customer']) if customers.find(r['customer']) else 'a customer'} waits for an answer"})
    for p in permissions.listed("held"):
        if not inbox.unread(p["email"]) and not any(i["customer"] == p["email"] for i in items if i["kind"] == "opt_out"):
            out.append({"kind": "owner.contact", "ref": p["email"], "since": None, "text": f"{_id(p['email'])} may want no more messages: the owner decides"})
    return out


def options(people):
    """Everything that is useful and allowed for the team now, the most urgent first. Code takes them in this order if the Lead's AI fails."""
    out = []
    failed = [t for t in task_queue.every("failed") if t["kind"] != "conversation.reply" and routing.KINDS[t["kind"]].get("lead") and not t["payload"].get("by_lead") and (t["kind"] != "outreach.first" or outreach.may_start(customers.by_id(t["customer_id"])["email"]))
              and not db.row("SELECT 1 AS x FROM tasks WHERE dedupe=? AND id>?", t["dedupe"], t["id"])]
    for who in chats.unfinished():  # the most expensive silence: they wrote, and our own try to answer failed
        last = db.row("SELECT status, payload FROM tasks WHERE kind='conversation.reply' AND customer_id=? ORDER BY id DESC", _id(who))
        if not chats.silent_because(who) and last and last["status"] == "failed" and "by_lead" not in last["payload"]:
            out.append({"kind": "conversation.reply", "customer": who, "payload": {"by_lead": True}, "text": f"answer {_id(who)} ({stage(who)}): they wrote to us and our answer failed"})
    for t in failed:
        c = customers.by_id(t["customer_id"])
        out.append({"kind": t["kind"], "customer": c and c["email"], "lane": t["lane"], "payload": {**t["payload"], "by_lead": True}, "ref": t["dedupe"].split(":", 2)[-1].rpartition(":")[2],
                    "text": f"try again: {t['kind']} for {t['customer_id'] or 'the team'}. It failed after {t['attempts']} tries"})
    for who in sorted(outreach.silent_customers(), key=lambda w: stage(w) != "qualified"):
        if not _asked_about(who):
            out.append({"kind": "ask_owner.silent_customer", "customer": who, "text": f"ask the owner about a reminder for {_id(who)} ({stage(who)}): they talked to us and are silent for {_days(chats.everything(who)[-1]['at'])} days"})
    for who in outreach.follow_ups_due():
        out.append({"kind": "outreach.follow_up", "customer": who, "text": f"remind {_id(who)}: no answer to our letter for {_days(chats.everything(who)[-1]['at'])} days"})
    ready = [p for p in people if p["stage"] == "researched" and outreach.may_start(p["email"])]
    have = {o["customer"] for o in out if o["kind"] == "outreach.first"}
    for p in ready:
        if p["email"] not in have:
            out.append({"kind": "outreach.first", "customer": p["email"], "text": f"prepare the first letter to {p['id']}: researched {_days(customers.find(p['email'])['created'])} day(s) ago, not contacted yet"})
    found = research.not_looked_at()
    for f in found[:3]:
        out.append({"kind": "research.company", "customer": None, "lane": f"company:{f['domain']}", "payload": {"domain": f["domain"]}, "ref": f["domain"], "text": f"look into {f['company']} ({f['domain']}): on the list, not looked at yet"})
    if len(ready) + len(found) < NUMBERS["prospects_in_hand"] and research.more_to_find():
        out.append({"kind": "research.find", "customer": None, "text": f"find new companies: only {len(ready) + len(found)} in hand, we want {NUMBERS['prospects_in_hand']}"})
    return out


def _asked_about(who):
    """The owner has this question already, or answered it since this customer last wrote and since our last letter."""
    last = chats.everything(who)[-1]["at"]
    return db.row("SELECT 1 AS x FROM inbox WHERE kind='silent_customer' AND customer_id=? AND (state='open' OR answer='leave' OR created>?)", _id(who), last)


def _work_since(at):
    """Finished and failed work since the last look: kinds and numbers from our records, never a text that a customer or a page wrote."""
    out = []
    for r in db.rows("SELECT kind, status, count(*) AS n FROM tasks WHERE updated>? AND kind!='lead.plan' AND status IN ('completed','failed','running','pending') GROUP BY kind, status ORDER BY status, kind", at):
        out.append(f"{r['n']} x {r['kind']}: {({'pending': 'waiting', 'running': 'running now'}).get(r['status'], r['status'])}")
    return out


def look(s):
    enforcement.running()
    people, seen = team(), db.setting("lead_seen") or 0
    new = [e for e in events.since(seen) if e["kind"] in events.WAKES_LEAD]
    counts = {}
    for p in people:
        counts[p["stage"]] = counts.get(p["stage"], 0) + 1
    last = db.row("SELECT max(updated) AS at FROM tasks WHERE kind='lead.plan' AND status='completed'")["at"] or 0
    letters = db.row("SELECT count(*) AS n FROM inbox WHERE kind='first_letter' AND state='open'")["n"]
    return {"desk": {"progress": goal.progress(), "people": people, "counts": counts, "options": options(people) if enforcement.RULES["team_works_alone"] else [], "for_owner": for_owner(),
                     "work": _work_since(last), "limits": [f"at most {NUMBERS['first_letters_per_day']} first letters a day, each needs the owner's yes ({letters} wait now)", f"at most {NUMBERS['max_follow_ups']} reminders for one person, {NUMBERS['follow_up_after_days']} days apart",
                                                        "nobody writes to a person who stopped or paused. Only the owner approves an order, a price or a new build"],
                     "happened": [f"{e['kind']}{' (' + e['customer_id'] + ')' if e['customer_id'] else ''}" for e in new][-30:], "seen": max([e["n"] for e in new] + [seen])}}


def _choice(said, name, count, most):
    """A list of numbers from one of the two lists. Anything else is not usable."""
    chosen = []
    for c in said.get(name) or []:
        if type(c["n"]) is not int or not 1 <= c["n"] <= count:
            raise ValueError(f"{name} {c['n']} does not exist")
        if c["n"] not in [x["n"] for x in chosen]:
            chosen.append({"n": c["n"], "why": str(c.get("why") or "")[:200]})
    return chosen[:most]


def plan(s):
    """The AI judges the situation and chooses numbers from two lists: work for the team, and what the owner should do first. Any other answer is not used."""
    d, most = s["desk"], NUMBERS["lead_tasks_per_run"]
    mine = d.get("for_owner") or []
    in_order = lambda items, n: [{"n": i, "why": "next in the normal order"} for i in range(1, len(items) + 1)][:n]
    if not d["options"] and not mine:
        return {"desk": {**d, "chosen": [], "urgent": [], "by": "code", "note": "", "problem": "", "gap": ""}}
    lines = lambda rows, none: "\n".join(f"- {x}" for x in rows) or f"- {none}"
    count = lambda rows, none: "\n".join(f"{i}. {o['text']}" for i, o in enumerate(rows, 1)) or none
    ask = CARD["job"].format(goal=goal.sentence(d["progress"]), happened=lines(d["happened"], "nothing new"), most=most, customers=lines([f"{k}: {n}" for k, n in d["counts"].items()], "none yet"),
                             options=count(d["options"], "(nothing is possible now)"), work=lines(d.get("work") or [], "none"), limits=lines(d.get("limits") or [], "none"), for_owner=count(mine, "(nothing)"))
    try:
        said = parse(cards.ask(CARD, [{"role": "user", "content": ask}], "team:lead")["text"])
        if not isinstance(said, dict) or not isinstance(said["choose"], list):
            raise ValueError("choose must be a list")
        chosen, urgent = _choice(said, "choose", len(d["options"]), most), _choice(said, "owner_first", len(mine), 3)
        out = {**d, "chosen": chosen, "urgent": urgent or in_order(mine, 1), "by": "lead", "note": str(said.get("note") or "")[:300], "problem": str(said.get("problem") or "")[:300], "gap": ""}
        if d["options"] and not chosen:  # something useful is possible, so "nothing" is not accepted: work must not stand still because an AI said all is well
            out.update(chosen=in_order(d["options"], 1), by="code", gap="The Lead chose no work although some is possible. Our code started the most urgent one.")
        return {"desk": out}
    except Exception as err:
        trace.write("team:lead", "plan by code", agent="lead", why=f"the Lead's AI gave no usable plan: {str(err)[:200]}")
        return {"desk": {**d, "chosen": in_order(d["options"], most), "urgent": in_order(mine, 3), "by": "code", "note": "", "problem": "", "gap": ""}}


def assign(s):
    """Each choice becomes a task with a clear end. Code looks again if it is still possible: the AI needed time, and the world moved. The gate looks once more before the work itself runs."""
    d, given, asked = s["desk"], [], []
    now = {(o["kind"], o.get("customer"), o.get("ref", "")) for o in options(team())} if d["chosen"] else set()
    for c in d["chosen"]:
        o = d["options"][c["n"] - 1]
        enforcement.check("lead", "give_task")
        if (o["kind"], o.get("customer"), o.get("ref", "")) not in now:
            continue
        if o["kind"] == "ask_owner.silent_customer":
            who = o["customer"]
            inbox.add("silent_customer", f"{who} ({stage(who)}) talked to us and has not answered for {_days(chats.everything(who)[-1]['at'])} days.",
                      "Should we send one reminder? Look at their last words first: they may have told us why.", who)
            asked.append(_id(who))
            continue
        tid = task_queue.add(o["kind"], o["customer"], lane=o.get("lane"), payload=o.get("payload"), why=c["why"], by="lead", ref=o.get("ref", ""))
        given.append({"task": tid, "kind": o["kind"], "customer": o["customer"] and _id(o["customer"]), "why": c["why"]})
    if given or asked:
        events.record("tasks given", "lead", chosen_by=d["by"], tasks=given, asked_owner_about=asked or None, not_chosen=len(d["options"]) - len(d["chosen"]))
    return {"desk": {**d, "given": given, "for_owner": for_owner() if asked else d.get("for_owner") or [], "asked": asked}}


def tell_owner(s):
    """The numbers and the waiting list come from code. Only the lines "The Lead thinks" are the AI's own opinion."""
    d = s["desk"]
    mine, first = d["for_owner"], [d["for_owner"][u["n"] - 1]["text"] for u in d["urgent"]]
    lines = [goal.sentence(d["progress"]), "Customers: " + (", ".join(f"{n} {k}" for k, n in d["counts"].items()) or "none yet") + ".",
             "New tasks: " + (", ".join(f"{g['kind']}{' for ' + g['customer'] if g['customer'] else ''}" for g in d["given"]) or "none") + "."]
    if not d["options"]:
        lines.append("The team has no useful work now.")
    if d["gap"]:
        lines.append(d["gap"])
    lines.append(f"Waiting for you: {len(mine)}. First: {'; '.join(first)}." if mine else "Nothing waits for you.")
    if d["progress"]["state"] in ("at risk", "missed"):
        lines.insert(1, "We are behind the goal.")
    lines += [f"The Lead thinks: {x}" for x in (d["problem"], d["note"]) if x]
    enforcement.check("lead", "report")
    inbox.add("report", "\n".join(lines), "the Lead's newest report", ref="lead")
    db.setting("lead_seen", d["seen"])
    return result("done", f"{len(d['given'])} task(s) given, goal {d['progress']['state']}", given=d["given"], chosen_by=d["by"], urgent=first, asked_owner_about=d["asked"])


def build():
    g = StateGraph(Work)
    order = [look, plan, assign, tell_owner]
    for step in order:
        g.add_node(step.__name__, step)
    for a, b in zip([START, *(f.__name__ for f in order)], [*(f.__name__ for f in order), END]):
        g.add_edge(a, b)
    return g.compile()
