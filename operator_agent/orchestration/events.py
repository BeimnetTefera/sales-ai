"""The history: every important action, decision and change of state, one line each. The database refuses to change or delete a line.

Some events also wake the Lead. An ordinary customer message does not.
`kind` says it in plain words. The events that a report or an audit looks for also have a fixed `name` (NAMES). A customer's words are not copied into "message received":
the event points to the message by its number, and the words are in the chat.
"""
import json
import time

from operator_agent.persistence import customers, database as db

WAKES_LEAD = {"customer qualified", "contact stopped", "contact allowed again", "work paused", "work resumed", "order waiting", "order approved", "order refused", "order cancelled",
              "factory refused order", "factory submission blocked", "build failed", "app live", "research done", "outreach sent", "owner refused draft", "task failed", "goal changed"}
NAMES = {
    "customer message received": "CUSTOMER_MESSAGE_RECEIVED", "customer reply sent": "CUSTOMER_REPLY_SENT", "intent classified": "INTENT_CLASSIFIED",
    "contact stopped": "CONTACT_PAUSED", "contact held": "CONTACT_PAUSED", "contact paused": "CONTACT_PAUSED", "contact allowed again": "CONTACT_RESUMED",
    "price not accepted": "PRICE_NOT_ACCEPTED", "price agreed": "PRICE_AGREED",
    "cancel requested": "ORDER_CANCEL_REQUESTED", "order cancelled": "ORDER_CANCELLED", "work paused": "ORDER_PAUSED", "order on hold": "ORDER_PAUSED",
    "requirement changed": "REQUIREMENT_CHANGED",
    "order approved": "OWNER_APPROVAL_GRANTED", "build again": "OWNER_APPROVAL_GRANTED",
    "factory submission blocked": "FACTORY_SUBMISSION_BLOCKED", "order placed": "FACTORY_ORDER_SUBMITTED", "app live": "DELIVERY_COMPLETED",
    "task failed": "TASK_FAILED", "lead failed": "TASK_FAILED", "task will be tried again": "TASK_RETRIED",
}


def record(kind, actor, customer=None, task_id=None, /, **data):
    """Saved in the same transaction as the change it describes, together with the Lead's wake-up."""
    from operator_agent.orchestration import task_queue
    with db.tx():
        cid = (customers.ensure(customer)["id"] if "@" in str(customer) or not str(customer).startswith("C-") else customer) if customer else None
        n = db.run("INSERT INTO events (at,kind,name,actor,customer_id,order_id,task_id,data) VALUES (?,?,?,?,?,?,?,?)", time.time(), kind, NAMES.get(kind), actor, cid, data.get("order"), task_id,
                   json.dumps({k: v for k, v in data.items() if v is not None}, ensure_ascii=False, default=str)).lastrowid
        if kind in WAKES_LEAD:
            task_queue.wake_lead(kind)
        return n


def since(n, kinds=None):
    """kinds: plain words or fixed names."""
    out = [{**r, "name": r["name"] or NAMES.get(r["kind"]), "data": json.loads(r["data"])} for r in db.rows("SELECT * FROM events WHERE n>? ORDER BY n", n)]
    return [e for e in out if not kinds or e["kind"] in kinds or e["name"] in kinds]


def of(customer, last=50):
    c = customers.find(customer)
    return [{**r, "name": r["name"] or NAMES.get(r["kind"]), "data": json.loads(r["data"])} for r in db.rows("SELECT * FROM (SELECT * FROM events WHERE customer_id=? ORDER BY n DESC LIMIT ?) ORDER BY n", c["id"], last)] if c else []
