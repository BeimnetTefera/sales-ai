"""What waits for the owner: a message no AI could read, a letter to approve, a failed build, a cancellation. An item can hold the company's orders until it is decided."""
import json
import time

from operator_agent.orchestration import events
from operator_agent.persistence import customers, database as db


def _item(r):
    return {**r, "data": json.loads(r["data"]), "customer": (customers.by_id(r["customer_id"]) or {}).get("email")} if r else None


def add(kind, text, why, who=None, ref="", holds=False, **data):
    """One open item per kind, customer and ref. A second one updates the first. Returns True if it is new."""
    with db.tx():
        c = customers.ensure(who) if who else None
        have = db.row("SELECT id FROM inbox WHERE kind=? AND ifnull(customer_id,'')=? AND ref=? AND state='open'", kind, c["id"] if c else "", ref)
        if have:
            db.run("UPDATE inbox SET text=?, why=?, data=? WHERE id=?", text[:4000], why[:400], json.dumps(data), have["id"])
            return False
        db.run("INSERT INTO inbox (kind,customer_id,company,ref,text,why,data,holds,created) VALUES (?,?,?,?,?,?,?,?,?)", kind, c and c["id"], c and c["company"], ref, text[:4000], why[:400], json.dumps(data), int(holds), time.time())
        if kind != "report":
            events.record("owner asked", "code", c and c["id"], about=kind, why=why[:200])
        return True


def get(item_id):
    return _item(db.row("SELECT * FROM inbox WHERE id=?", item_id))


def open_items(kind=None):
    return [_item(r) for r in db.rows("SELECT * FROM inbox WHERE state='open' AND (? IS NULL OR kind=?) ORDER BY id", kind, kind)]


def holding(who):
    """Items that stop this company's orders."""
    return [_item(r) for r in db.rows("SELECT * FROM inbox WHERE state='open' AND holds=1 AND company=? ORDER BY id", customers.company_of(who))]


def unread(who):
    """A message of this person that nobody has understood yet: the AI failed, or it is too long. It may be "stop writing to me", so nothing goes out."""
    c = customers.find(who)
    return bool(c and db.row("SELECT 1 AS x FROM inbox WHERE state='open' AND kind IN ('unread','too_long') AND customer_id=?", c["id"]))


def too_long(who):
    """A message that only the owner can read is still open."""
    c = customers.find(who)
    return bool(c and db.row("SELECT 1 AS x FROM inbox WHERE state='open' AND kind='too_long' AND customer_id=?", c["id"]))


def seen(item_id):
    """The owner has read it. It stays open: reading solves nothing."""
    with db.tx():
        i = get(item_id)
        db.run("UPDATE inbox SET data=? WHERE id=?", json.dumps({**i["data"], "read_at": time.time()}), item_id)
        events.record("owner read it", "owner", i["customer_id"], about=i["kind"], item=item_id, message_ids=i["data"].get("message_ids"))


def close(item_id, answer, by="owner"):
    with db.tx():
        i = get(item_id)
        if not i or i["state"] != "open":
            raise ValueError("this is already decided")
        db.run("UPDATE inbox SET state='closed', answer=?, decided=? WHERE id=?", answer, time.time(), item_id)
        if i["kind"] != "report":
            events.record("owner decided" if by == "owner" else "owner item closed", by, i["customer_id"], about=i["kind"], answer=answer)
        return i


def close_all(kind, who, why):
    c = customers.find(who)
    for r in db.rows("SELECT id FROM inbox WHERE state='open' AND kind=? AND customer_id=?", kind, c["id"]) if c else []:
        close(r["id"], why, by="code")
