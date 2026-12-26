"""May we write to this person? open, checking (an AI is reading a possible "no more messages"), paused (not before a date), held (the owner has to look), stopped (they said no more).

Every message that asks for silence has its own row in contact_rules, and the owner answers each row on its own. The state of a person is never saved as an answer: get() works it out
from all rows that still count, the strictest first. So an answer about one message can never open what another message closed, and a pause ends by its date, also if nothing runs that day.
A customer's message can only add a row or make its own row stricter. Only the owner, or the date of a pause, ends one.
"""
import datetime
import json
import time

from operator_agent.orchestration import events
from operator_agent.persistence import customers, database as db

STRICT = ("checking", "paused", "held", "stopped")  # later is stricter


def today():
    """The date on this computer, as everywhere in this app."""
    return datetime.date.today()


def a_date(text):
    """A day in the future (at most two years) as YYYY-MM-DD, or None."""
    try:
        day = datetime.date.fromisoformat(str(text).strip())
    except ValueError:
        return None
    return day.isoformat() if today() < day <= today() + datetime.timedelta(days=731) else None


def _rule(r):
    return {**r, "message_ids": json.loads(r["message_ids"])}


def rules(who):
    """What keeps us silent now, oldest first."""
    c = customers.find(who)
    return [_rule(r) for r in db.rows("SELECT * FROM contact_rules WHERE customer_id=? AND ended IS NULL AND (kind<>'paused' OR until>?) ORDER BY n", c["id"], today().isoformat())] if c else []


def get(who):
    c = customers.find(who)
    r = db.row("SELECT * FROM permissions WHERE customer_id=?", c["id"]) if c else None
    out, now = r or {"no_offers": 0}, rules(who)
    if not now:
        return {**out, "contact": "open", "set_by": out.get("set_by"), "why": None, "text": None, "message_ids": [], "until": None}
    top = max(now, key=lambda x: (STRICT.index(x["kind"]), x["set_by"] == "owner", x["until"] or "", x["n"]))
    same = [x for x in now if x["kind"] == top["kind"]]
    return {**out, "contact": top["kind"], "set_by": top["set_by"], "why": top["why"], "until": top["until"] if top["kind"] == "paused" else None, "at": top["at"],
            "text": "\n\n".join(x["text"] for x in same if x["text"]) or None, "message_ids": list(dict.fromkeys(i for x in same for i in x["message_ids"]))}


def _summary(who):
    """The same answer in the permissions table, for people who look into the file. No code reads it to decide."""
    p = get(who)
    db.run("UPDATE permissions SET contact=?, set_by=?, why=?, text=?, message_ids=?, at=? WHERE customer_id=?", "held" if p["contact"] == "paused" else p["contact"], p["set_by"], p["why"],
           p["text"] and p["text"][:2000], json.dumps(p["message_ids"]), time.time(), customers.ensure(who)["id"])


def ref_of(ids, by="owner"):
    return "+".join(ids) or f"(no message) {by}"


def _put(who, kind, by, why, text, ids, until=None, ref=None):
    """One row per message. An AI can make it stricter, never softer, and never bring back what the owner has ended. The owner can set it to anything."""
    c, ref = customers.ensure(who)["id"], ref or ref_of(ids, by)
    for r in rules(who):  # our own check of these messages is over
        if r["kind"] == "checking" and r["ref"] != ref and set(r["message_ids"]) <= set(ids):
            db.run("UPDATE contact_rules SET ended=?, answer='checked' WHERE n=?", time.time(), r["n"])
    have = db.row("SELECT * FROM contact_rules WHERE customer_id=? AND ref=?", c, ref)
    if have and by != "owner" and (STRICT.index(have["kind"]) >= STRICT.index(kind) if have["ended"] is None else have["answer"] not in ("checked", None)):
        return False
    if have:
        db.run("UPDATE contact_rules SET kind=?, until=?, set_by=?, why=?, text=COALESCE(NULLIF(?,''),text), at=?, ended=NULL, answer=NULL WHERE n=?", kind, until, by, why, (text or "")[:4000], time.time(), have["n"])
    else:
        db.run("INSERT INTO contact_rules (customer_id,ref,message_ids,kind,until,text,why,set_by,at) VALUES (?,?,?,?,?,?,?,?,?)", c, ref, json.dumps(list(ids)), kind, until, (text or "")[:4000], why, by, time.time())
    _summary(who)
    return True


def closed(who):
    """'stopped', 'held', 'paused', or None if we may write."""
    c = get(who)["contact"]
    return None if c == "open" else "held" if c == "checking" else c


def ask_owner(who, ids, text, why, **evidence):
    """Every silence is shown to the owner once per message, with the customer's words. The silence does not wait for the answer."""
    from operator_agent.policies import inbox
    inbox.add("opt_out", text or "(their words were not kept)", f"{why}. We write nothing to them. Please say what they really want.", who, "+".join(ids), message_ids=list(ids), **evidence)


def stop(who, by, why, text="", ids=(), ref=None):
    with db.tx():
        was = get(who)["contact"]
        if _put(who, "stopped", by, why, text, ids, ref=ref):
            events.record("no contact confirmed" if by == "owner" and was == "stopped" else "contact stopped", by, who, why=why, message_ids=list(ids), until="the owner allows it")


def checking(who, ids, text):
    """Silent while the second agent reads."""
    with db.tx():
        _put(who, "checking", "intent", "our agents are checking", text, ids)


def checked_fine(who, ids):
    """The agents agree: these messages ask for no silence. Ends only our own check of them."""
    with db.tx():
        for r in rules(who):
            if r["kind"] == "checking" and set(r["message_ids"]) <= set(ids):
                db.run("UPDATE contact_rules SET ended=?, answer='checked' WHERE n=?", time.time(), r["n"])
        _summary(who)


def hold(who, ids, text, why):
    with db.tx():
        if _put(who, "held", "intent", why, text, ids):
            events.record("contact held", "intent", who, why=why, message_ids=list(ids))


def pause(who, by, ids, text, why, until, ref=None):
    """Silent before this day. From this day on the row does not count any more."""
    until = a_date(until)
    if not until:
        raise ValueError("write a day in the future like 2027-03-03: the first day we may write to them again")
    with db.tx():
        if _put(who, "paused", by, why, text, ids, until, ref):
            events.record("contact paused", by, who, why=why, message_ids=list(ids), until=until)


def end(who, refs, answer, by="owner"):
    """These messages do not close the contact (any more). The rows of other messages stay. Returns True if we may write now."""
    with db.tx():
        was = get(who)["contact"]
        for ref in refs:
            db.run("UPDATE contact_rules SET ended=?, answer=?, set_by=? WHERE customer_id=? AND ref=? AND ended IS NULL", time.time(), answer, by, customers.ensure(who)["id"], ref)
        _summary(who)
        now = get(who)["contact"]
        if was != "open" or by == "code":
            events.record("contact allowed again" if now == "open" else "one contact limit ended", by, who, was=was, messages=list(refs), note=answer, still=None if now == "open" else now)
        return now == "open"


def due():
    """Pauses whose day has come and that nobody has looked at since. They do not count any more; the heartbeat cleans up after them."""
    return [_rule(r) for r in db.rows("SELECT * FROM contact_rules WHERE kind='paused' AND ended IS NULL AND until<=? ORDER BY n", today().isoformat())]


def pause_was(who, ids):
    """The day until which these messages asked us to wait, if that day has come. The writer must know it."""
    return max((r["until"] for r in db.rows("SELECT r.* FROM contact_rules r JOIN customers c ON c.id=r.customer_id WHERE c.email=? AND r.kind='paused' AND r.until<=?", customers.clean(who), today().isoformat())
                if set(json.loads(r["message_ids"])) & set(ids)), default=None)


def no_offers(who, set_it=False):
    if set_it and not get(who)["no_offers"]:
        with db.tx():
            db.run("UPDATE permissions SET no_offers=1 WHERE customer_id=?", customers.ensure(who)["id"])
            events.record("no more offers", "intent", who)
    return bool(get(who)["no_offers"])


def listed(*contact):
    people = db.rows("SELECT DISTINCT c.email FROM contact_rules r JOIN customers c ON c.id=r.customer_id WHERE r.ended IS NULL ORDER BY r.n")
    return [{**p, "email": x["email"], "rules": [r["ref"] for r in rules(x["email"])]} for x in people if (p := get(x["email"]))["contact"] in contact]
