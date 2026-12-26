"""Brings older records up to date, once. The JSON files from before 2026-12-25 come into the database when it is made, and stay where they are."""
import json
import time

from operator_agent.persistence import customers, database as db


def _read(folder, name, empty):
    f = folder / name
    return json.loads(f.read_text()) if f.exists() else empty


def bring_in(folder):
    chats, companies, orders = _read(folder, "chats.json", {}), _read(folder, "companies.json", {}), _read(folder, "orders.json", [])
    if not (chats or companies or orders):
        return
    for who, chat in chats.items():
        cid = customers.ensure(who, source="old records")["id"]
        contact = "stopped" if chat.pop("stopped", False) else "held" if chat.get("contact_held") else "open"
        held = chat.pop("contact_held", None) or {}
        db.run("UPDATE permissions SET contact=?, no_offers=?, why=?, text=?, message_ids=?, set_by='old records', at=strftime('%s','now') WHERE customer_id=?",
               contact, int(bool(chat.pop("no_offers", False))), held.get("why"), held.get("text"), json.dumps(held.get("ids", [])), cid)
        for key in ("told", "promised"):
            for text in chat.pop(key, []):
                db.run("INSERT INTO memory (scope,subject,key,value,source,at) VALUES ('customer',?,?,?,'old records',strftime('%s','now'))", cid, key, text)
        db.run("INSERT OR REPLACE INTO chats VALUES (?,?)", cid, json.dumps(chat, ensure_ascii=False))
    for key, company in companies.items():
        db.run("INSERT OR REPLACE INTO companies VALUES (?,?)", key, json.dumps(company, ensure_ascii=False))
    for n, o in enumerate(orders, 1):
        db.run("INSERT INTO orders (n,id,customer_id,customer,product,wants,price,approval,state,asked,decided) VALUES (?,?,?,?,?,?,?,?,?,?,?)", n, o["id"],
               customers.ensure(o["customer"], source="old records")["id"], o["customer"], o["product"], o["wants"], o["price"], o.get("approval"), o["state"], o.get("asked"), o.get("decided"))
    db.run("INSERT INTO events (at,kind,actor,data) VALUES (strftime('%s','now'),'old records brought in','system',?)", json.dumps({"chats": len(chats), "companies": len(companies), "orders": len(orders)}))


def version_2():
    """Before, everyone with the same email domain was one company. Now that needs evidence (persistence/customers.py). Records that were joined only by the domain are taken apart,
    each person keeps what they said themselves, and the owner is asked if they belong together."""
    from operator_agent.agents.conversation import companies
    for c in db.rows("SELECT * FROM customers WHERE source='research'"):
        customers.trust_research(c["email"])
    apart = 0
    for r in db.rows("SELECT key, data FROM companies"):
        if "@" not in r["key"] and "." in r["key"] and customers.domain_status(r["key"]) != "company":
            companies.split(r["key"], json.loads(r["data"]))
            apart += 1
    customers.recount()
    for domain in {customers.domain_of(c["email"]) for c in customers.every()}:
        customers.ask_owner(domain)
    db.run("UPDATE orders SET sent_as = product || '-' || id || CASE WHEN attempt > 1 THEN '-try' || attempt ELSE '' END WHERE state='placed' AND sent_as IS NULL")
    db.run("INSERT INTO events (at,kind,actor,data) VALUES (?,'records brought up to date','system',?)", time.time(), json.dumps({"version": 2, "company_records_taken_apart": apart}))


def version_3():
    """Before, an order kept its first text when the customer changed their mind. Now each text is a version. An order that is not at the factory yet gets the customer's newest answers,
    and then needs a new approval. Someone who was silenced without the owner knowing is shown to the owner once."""
    from operator_agent.agents.conversation import companies
    from operator_agent.agents.delivery import orders
    from operator_agent.policies import permissions
    changed = 0
    for o in orders.every():
        if not orders.version(o["id"], o["version"]):
            wish, _, told = o["wants"].partition(orders.TOLD)
            facts = [f for f in told.split(" / ") if f]
            known = companies.needs(o["customer"])
            missing = o["state"] in ("waiting", "sending") and [n for n, v in known.items() if v.lower() not in o["wants"].lower()]
            orders._add_version(o, 1, o["wants"], wish, facts, {n: v for n, v in known.items() if n not in (missing or [])}, [], "old records")
            db.run("UPDATE orders SET approved_version = CASE WHEN approved_for IS NOT NULL THEN 1 END, sent_version = CASE WHEN sent_as IS NOT NULL OR unclear=1 THEN 1 END WHERE id=?", o["id"])
            changed += bool(missing and orders.renew(o["customer"], []))
    for p in db.rows("SELECT p.*, c.email FROM permissions p JOIN customers c ON c.id=p.customer_id WHERE p.contact='stopped' AND p.set_by='customer'"):
        permissions.ask_owner(p["email"], json.loads(p["message_ids"]), p["text"] or "", "they were silenced before we showed this to you")
    db.run("INSERT INTO events (at,kind,actor,data) VALUES (?,'records brought up to date','system',?)", time.time(), json.dumps({"version": 3, "orders_with_newer_wishes": changed}))


def version_4():
    """Before, a person had one contact state and an answer about one message opened all of it. Now every message has its own row (policies/permissions.py): one for the state we had,
    and one for each message that still waits for the owner. And an order knows which price the customer agreed to. A price question that is open now holds the order."""
    from operator_agent.agents.delivery import orders
    from operator_agent.policies import inbox, permissions, requests
    waiting = [i for kind in ("opt_out", "too_long") for i in inbox.open_items(kind)]
    for p in db.rows("SELECT p.*, c.email FROM permissions p JOIN customers c ON c.id=p.customer_id WHERE p.contact<>'open'"):
        if db.row("SELECT 1 AS x FROM contact_rules WHERE customer_id=?", p["customer_id"]):
            continue
        ids, by = json.loads(p["message_ids"]), p["set_by"] or "old records"
        mine = [i for i in waiting if i["customer"] == p["email"]]
        rest = [m for m in ids if p["contact"] == "stopped" or m not in {x for i in mine for x in i["data"].get("message_ids", [])}]
        if p["contact"] == "stopped" or rest or not mine:
            permissions._put(p["email"], p["contact"], by, p["why"] or "from before", p["text"], rest)
        for i in mine:
            permissions._put(p["email"], "held", "intent", i["why"], i["text"], i["data"].get("message_ids", []))
    for o in orders.every():
        if not orders.prices(o["id"]):
            orders._add_price(o, "agreed", o["price"], o["price"], "(from before we kept this)", [], o["customer"])
            q = requests.last(o["customer"])
            if o["state"] in ("waiting", "sending", "submitting") and q and q["state"] == "waiting" and q["asked"] >= (o["asked"] or 0):
                orders.price_refused(o["customer"], [], q["message"], None)
    db.run("INSERT INTO events (at,kind,actor,data) VALUES (?,'records brought up to date','system',?)", time.time(), json.dumps({"version": 4}))
