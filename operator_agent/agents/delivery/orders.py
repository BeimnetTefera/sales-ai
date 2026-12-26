"""Pilot orders. The AI can only pass on a customer's yes. The code sets the price, the owner approves, the code sends.

waiting -> (owner approves) sending -> (gate) submitting -> placed -> the factory's own states        waiting -> refused, or cancelled (the customer asked, the owner confirmed)
sending -> waiting (the approval ended: the customer stopped, doubted, ...)      submitting -> rejected (the factory said no)      placed + failed -> (owner) built again, or ended

An approval is a permission under today's conditions, not a command. gate() looks at everything again directly before every call to the factory, in the same database
transaction that marks the order "submitting". A stop that is saved before that moment wins. A stop that comes later finds "submitting" and knows that it may be too late.
We cannot make our database and the factory change together: between our mark and the factory's answer nobody can be sure. So after a call without an answer the order is
"unclear", and before we say that it was not sent we ask the factory. The same number sent twice is one order there.
"""
import hashlib
import json
import os
import re
import threading
import time

import yaml

from operator_agent.agents.conversation import companies, salesperson
from operator_agent.factory import client
from operator_agent.orchestration import events, task_queue
from operator_agent.persistence import customers, database as db
from operator_agent.policies import approvals, inbox, permissions, requests

PRODUCT_LEASE = 120  # seconds: after this another process may take over a call to the factory
OPEN = ("waiting", "sending", "submitting")  # not at the factory yet
OVER = ("refused", "cancelled", "rejected", "ended")  # this order is finished: the company may order again
_sending = threading.RLock()


def every():
    return [_plain(o) for o in db.rows("SELECT * FROM orders ORDER BY n")]


def get(order_id):
    o = db.row("SELECT * FROM orders WHERE id=?", order_id)
    return o and _plain(o)


def _plain(o):
    return {**o, "price": int(o["price"]) if o["price"] == int(o["price"]) else o["price"]}  # 500, not 500.0


def _set(order_id, **new):
    db.run(f"UPDATE orders SET {', '.join(k + '=?' for k in new)} WHERE id=?", *new.values(), order_id)


def _mine(customer, product):
    return [o for o in every() if customers.company_of(o["customer"]) == customers.company_of(customer) and o["product"] == product]


def current(customer, product):
    mine = [o for o in _mine(customer, product) if o["state"] not in OVER]
    return mine[-1] if mine else None


def place(customer, product, wants, told=()):
    """One pilot per company, also when a colleague says yes. A second yes finds the first order instead of making a new one."""
    with db.tx():
        if current(customer, product) or companies.blocked(customer):
            return False
        c = customers.ensure(customer)
        card = yaml.safe_load(approvals.card_for(salesperson.CARD.read_text(), customer, product)[0])
        special = approvals.open_for(customer, product)
        n = max(db.row("SELECT max(n) AS n FROM orders")["n"] or 0, db.row("SELECT count(DISTINCT order_id) AS n FROM order_versions")["n"]) + 1  # a number is never used twice: old versions keep it
        text = _text(wants, told)
        db.run("INSERT INTO orders (n,id,customer_id,customer,product,wants,price,approval,state,asked) VALUES (?,?,?,?,?,?,?,?,'waiting',?)", n, f"P{n}", c["id"], c["email"], product,
               text, card["price"]["amount"], special["id"] if special else None, time.time())
        answers = companies.answers(customer)
        _add_version(get(f"P{n}"), 1, text, wants, [t for t in told if t not in answers], companies.needs(customer), [m["id"] for m in _waiting(customer)], c["email"])
        _add_price(get(f"P{n}"), "agreed", card["price"]["amount"], card["price"]["amount"], str(wants)[:300], [m["id"] for m in _waiting(customer)], c["email"])
        events.record("order waiting", "conversation", c["id"], order=f"P{n}", price=card["price"]["amount"])
        return True


TOLD = " | The customer told us (newest last, a newer line replaces an older one): "


def _text(wish, facts):
    """What the factory gets."""
    return wish[:300] + (TOLD + " / ".join(facts) if facts else "")


def _waiting(customer):
    from operator_agent.persistence import chats
    return chats.waiting(customer)


def version(order_id, n):
    r = db.row("SELECT * FROM order_versions WHERE order_id=? AND version=?", order_id, n)
    return {**r, **{k: json.loads(r[k]) for k in ("told", "form", "message_ids")}} if r else None


def versions(order_id):
    return [version(order_id, r["version"]) for r in db.rows("SELECT version FROM order_versions WHERE order_id=? ORDER BY version", order_id)]


def _add_version(o, n, text, wish, told, form, ids, by):
    db.run("INSERT INTO order_versions (order_id,version,text,wish,told,form,message_ids,said_by,at,price) VALUES (?,?,?,?,?,?,?,?,?,?)", o["id"], n, text, wish, json.dumps(told, ensure_ascii=False), json.dumps(form, ensure_ascii=False), json.dumps(list(ids)), by, time.time(), o["price"])


# The price. order_prices keeps every step: "agreed" (the customer said yes to this price) and "rejected" (they do not accept it, price = what they offer, if they said a number).
# If the newest step is "rejected", nobody can approve or send the order. Only the customer's own yes to the price they can have now ends that, and then the owner has to approve again.

def _add_price(o, kind, price, was, quote, ids, by):
    db.run("INSERT INTO order_prices (order_id,kind,price,was,quote,message_ids,said_by,at) VALUES (?,?,?,?,?,?,?,?)", o["id"], kind, price, was, quote[:1000], json.dumps(list(ids)), customers.clean(by), time.time())


def prices(order_id):
    return [{**r, "message_ids": json.loads(r["message_ids"])} for r in db.rows("SELECT * FROM order_prices WHERE order_id=? ORDER BY n", order_id)]


def price_open(o):
    """The newest "I do not accept this price" that nobody has solved yet, or None."""
    last = (prices(o["id"]) or [None])[-1]
    return last if last and last["kind"] == "rejected" else None


def price_problem(o):
    """Why this order has no agreed price now, or ''."""
    talk, last = price_open(o), (prices(o["id"]) or [None])[-1]
    if talk:
        return f"{talk['said_by']} does not accept the price of {_n(o['price'])} USD: \"{talk['quote'][:300]}\"" + (f". They offer {_n(talk['price'])} USD" if talk["price"] else "") + ". Answer their price question first. Then they must say yes to the price"
    return "" if last and last["price"] == o["price"] else "the customer did not say yes to this price"


def _n(amount):
    return int(amount) if amount == int(amount) else amount


def offered(who):
    """The price this customer can have now: the owner's special price, or the list price."""
    return _n(yaml.safe_load(approvals.card_for(salesperson.CARD.read_text(), who, "delivery-harness")[0])["price"]["amount"])


def price_refused(who, ids, quote, offer, only_new=False):
    """They do not accept the price. An approval of this company's orders ends now. only_new: a second look at a message, so it adds nothing if we know it already."""
    with db.tx():
        for o in _mine(who, "delivery-harness"):
            talk = price_open(o)
            if o["state"] not in OPEN or (only_new and talk) or any(p["kind"] == "rejected" and ids and p["message_ids"] == list(ids) for p in prices(o["id"])):
                continue
            _add_price(o, "rejected", offer, o["price"], quote, ids, who)
            events.record("price not accepted", "customer", o["customer_id"], order=o["id"], price=o["price"], they_offer=offer, message_ids=list(ids), order_was=o["state"])
            take_back(o, price_problem(o))


def about_price(who, ids, letter, last, wants):
    """What this message means for the price of an order that is not at the factory yet. wants: what the intent agents read. Returns what the reply must say or ask."""
    o = current(who, "delivery-harness")
    if not o or o["state"] not in OPEN:
        return {}
    done = next((p for p in prices(o["id"]) if ids and p["message_ids"] == list(ids) and p["said_by"] == customers.clean(who) and p["n"] != prices(o["id"])[0]["n"]), None)
    now = offered(who)
    if wants.get("price_no"):
        offer = wants.get("price_offer")
        offer = offer if offer and offer < o["price"] else None  # "500 is too much" names our price, not theirs
        price_refused(who, ids, wants["price_no"], offer)
        requests.ask(who, "delivery-harness", f"another price for order {o['id']}: they do not accept {_n(o['price'])} USD" + (f", they offer {_n(offer)} USD" if offer else ", they named no other price"), letter, newer=True)
        return {}
    talk = price_open(o)
    goes = wants.get("go_on") or wants.get("order_yes")
    if done and done["kind"] == "agreed" or talk and goes and talk["said_by"] == customers.clean(who) and _names(now, letter, last):
        if not done:
            _agree(o, now, who, ids, goes)
        requests.withdraw(who, f"they said yes to {now} USD")
        return {"say": f"Thank you. The price for order {o['id']} is {now} USD. It waits for our owner's approval, and nothing is built before that."}
    q = requests.last(who)
    if talk and talk["said_by"] == customers.clean(who) and (goes or wants.get("check") in ("go_on", "buy") or not (q and q["state"] == "waiting")):
        return {"ask": f"Do you accept the price of {now} USD for this order?"}
    return {}


def _names(price, letter, last):
    """Is their yes a yes to exactly this price? They wrote the number, or they answer our question about it. "Go ahead" while their own offer is still open can mean the other price."""
    numbers = {float(n.replace(",", "")) for n in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", letter)}
    return float(price) in numbers or f"the price of {price} USD for this order?" in last or ("Would you like to go ahead" in last and re.search(rf"(?<![\d.]){re.escape(str(price))}(\.0)? USD", last) is not None)


def _agree(o, price, who, ids, quote):
    """The customer said yes to this price. Another price makes a new version, so that a yes of the owner from an old screen does not count for it."""
    with db.tx():
        take_back(o, "the price was talked about")
        o = get(o["id"])
        was = o["price"]
        _add_price(o, "agreed", price, was, quote, ids, who)
        if price != was:
            special, have = approvals.open_for(who, o["product"]), version(o["id"], o["version"])
            _set(o["id"], price=price, approval=special["id"] if special else None, version=o["version"] + 1)
            _add_version(get(o["id"]), o["version"] + 1, have["text"], have["wish"], have["told"], have["form"], ids, customers.clean(who))
        events.record("price agreed", "customer", o["customer_id"], order=o["id"], price=price, was=was, message_ids=list(ids))


def end_approval(who, why):
    """Something happened that only the owner can judge. The approval of this company's orders ends at this moment, not when we next try the factory: by then it can look solved."""
    for o in _mine(who, "delivery-harness"):
        if o["state"] in ("sending", "submitting"):
            take_back(o, why)


def renew(who, ids, told=(), wish=None):
    """Does the company want something else than their order says? Then the order gets a new version, and an approval of an older version ends. Always built from the newest records,
    so an older message can never bring back an older wish. Called in the transaction that saves the change.
    told: new facts in the customer's words. wish: the owner read the change in a message and wrote it down. Returns what changed, or None."""
    with db.tx():
        done = [_renew(o, who, ids, told, wish) for o in _mine(who, "delivery-harness") if o["state"] not in OVER]
        return done[-1] if done else None


def _new_facts(o, have, who, ids, told):
    """The writer also notes what customers say. It is our second chance if the form filler missed a change. But it likes to repeat the old wish after small talk (3 of 8 real runs),
    so a fact counts only if it brings a word or number of the new message that the order does not have yet, and if this message did not change the order already."""
    if o["customer"] != customers.clean(who) or o["state"] not in ("waiting", "sending") or have["message_ids"] == list(ids):
        return []
    from operator_agent.persistence import chats
    words = lambda text: set(re.findall(r"\d+|\w{4,}", text.lower()))
    fresh = words(" ".join((chats.message(who, i) or {}).get("text", "") for i in ids)) - words(o["wants"])
    return [t for t in told if t not in have["told"] and words(t) & fresh]


def _renew(o, who, ids=(), told=(), wish=None):
    with db.tx():
        o = get(o["id"])  # the caller may have read it before someone else changed it
        have = version(o["id"], o["version"]) if o["state"] not in OVER else None
        if not have:
            return None
        form = companies.needs(o["customer"])
        split = companies.split_answers(o["customer"])
        if split:  # two colleagues disagree: nothing is decided yet, and nothing goes out
            take_back(o, f"two colleagues gave different answers about {', '.join(split)}")
            return None
        changed = [n for n in {**have["form"], **form} if have["form"].get(n) != form.get(n)]
        facts = _new_facts(o, have, who, ids, told)
        if not changed and not facts and not wish:
            return None
        new_wish = wish or (form["need"] if "need" in changed and "need" in form else have["wish"])
        all_told = [*have["told"], *facts]
        text = _text(new_wish, [*all_told, *companies.answers(o["customer"])])
        n = o["version"] + 1
        _add_version(o, n, text, new_wish, all_told, form, ids, customers.clean(who))
        _set(o["id"], version=n, wants=text)
        events.record("requirement changed", "customer", o["customer_id"], order=o["id"], version=n, before=o["version"], about=changed or None, message_ids=list(ids), order_was=o["state"])
        out = {"order": o["id"], "version": n, "changed": ["need"] if wish else changed, "was": have["wish"], "now": new_wish, "state": o["state"], "approved": o["state"] == "sending"}
        if o["state"] == "placed":
            inbox.add("late_change", f"{who} changed what they want, but order {o['id']} is already at the factory.\nThe factory has: {(version(o['id'], o['sent_version'] or 1) or have)['text']}\nThey want now: {text}",
                      "The factory cannot change a running order. Please take care of it yourself. If you build again, the new build uses the new text, after your yes.", o["customer"], o["id"])
        else:
            take_back(o, f"the customer changed what they want.\nYou approved: {have['text']}\nThey want now: {text}")
        return out


def _second(o):
    """Another order of the same company that is on its way or at the factory. Two people can order as strangers, and later we learn that they are one company."""
    return next((x["id"] for x in _mine(o["customer"], o["product"]) if x["id"] != o["id"] and (x["state"] in ("submitting", "placed") or (x["state"] == "sending" and (o["state"] != "sending" or x["n"] < o["n"])))), None)


def why_not(o):
    """Why the owner cannot approve this order now, or ''. Never fills in what the customer did not say."""
    if price_problem(o):
        return price_problem(o)
    closed, open_points = permissions.closed(o["customer"]), companies.open_points(o["customer"])
    if closed and open_points:
        return f"we may not write to this customer, and we would still have to ask: {'; '.join(open_points)}"
    if _second(o):
        return f"their company already has order {_second(o)}, and we build one pilot per company"
    return companies.blocked(o["customer"], deciding=True)


def decide(order_id, yes, sure=False, seen=None):
    """sure: the owner confirmed an order of a customer we may not write to. seen: the version that was on the owner's screen. A yes counts only for that one."""
    o = get(order_id)
    if yes and o and o["state"] == "waiting":
        seen = seen if seen is not None else o["version"]
        if _renew(o, o["customer"]):
            raise ValueError(NEWER)
        if o["unclear"] and o["sent_version"] != o["version"]:  # the factory may have the older version. Then a new yes would change nothing there
            try:
                find_out(o)
            except Exception:
                raise ValueError("the factory did not answer when we sent the older version of this order, so it may have it, and it does not answer now. Please try again later") from None
    with db.tx():
        o = get(order_id)
        if not o or o["state"] != "waiting":
            raise ValueError("this order is already answered")
        if yes and seen != o["version"]:
            raise ValueError(NEWER)
        if yes and why_not(o):
            raise ValueError("not sent: " + why_not(o))
        closed = permissions.closed(o["customer"])
        if yes and closed and not sure:
            raise ValueError("Are you sure? This customer wants no messages from us, or may want none. They answered everything before, but we cannot tell them that it starts.")
        if not yes and o["unclear"]:
            raise ValueError("the factory did not answer when we sent this order, so it may have it. We ask the factory first. Please try again in a minute")
        _set(order_id, state="sending" if yes else "refused" if o["attempt"] == 1 else "ended", decided=time.time(), blocked=None, **(_approval(o, closed) if yes else {}))
        inbox_close(o, "the owner decided about the order")
        events.record("order approved" if yes else "order refused", "owner", o["customer_id"], order=order_id, price=o["price"], version=o["version"], approved_for=fingerprint(o) if yes else None)
    if yes:
        resume()


def inbox_close(o, why, kinds=None):
    for i in inbox.open_items():
        if i["ref"] == o["id"] and (not kinds or i["kind"] in kinds):
            inbox.close(i["id"], why, by="code")


def factory_id(o):
    """The factory takes the same number twice as one order. A new build after a failure gets a new number."""
    return f"{o['product']}-{o['id']}" + (f"-try{o['attempt']}" if o["attempt"] > 1 else "")


NEWER = "the customer changed what they want since this page was loaded. Please read the new text, then decide"


def fingerprint(o):
    """The exact order the owner said yes to. If anything in it changes, the approval is for something else."""
    return hashlib.sha256(json.dumps([o["id"], o["customer_id"], o["product"], o["wants"], float(o["price"]), o["attempt"]]).encode()).hexdigest()[:16]


def _approval(o, closed):
    return {"approved_for": fingerprint(o), "approved_version": o["version"], "approved_at": time.time(), "approved_closed": int(bool(closed))}


def gate(o):
    """May this order go to the factory at this moment? Returns (what to do, why).
    go. later = the approval stays, we look again. owner = the approval has ended, only the owner can give a new one. done = it is there already."""
    who = o["customer"]
    if o["sent_as"] == factory_id(o):
        return "done", "this order is already at the factory"
    if o["approved_version"] and o["approved_version"] != o["version"]:
        return "owner", f"you approved version {o['approved_version']}, and the customer now wants version {o['version']}"
    if o["approved_for"] != fingerprint(o) or (version(o["id"], o["approved_version"]) or {}).get("text") != o["wants"]:
        return "owner", "there is no approval for exactly this order"
    wish = price_problem(o) or companies.blocked(who, deciding=True, wish_only=True) or (_second(o) and f"their company already has order {_second(o)}")
    if wish:
        return "owner", wish
    contact = permissions.get(who)["contact"]
    if contact in ("held", "stopped", "paused") and not o["approved_closed"]:
        return "owner", "this customer wants no messages from us, or may want none, since you approved"
    if db.setting("stopped"):
        return "later", "\"Stop everything\" is on"
    if contact == "checking":
        return "later", "our agents are reading a message that may mean: no more contact"
    rest = companies.blocked(who, deciding=True)
    return ("later", rest) if rest else ("go", "")


def _blocked(o, what, why):
    """Not sent. The reason is written down once, and the owner sees it. The customer is told nothing: nothing happened."""
    with db.tx():
        new = o["blocked"] != why
        _set(o["id"], state="waiting" if what == "owner" else "sending", blocked=why, handing=None, **({"approved_for": None, "approved_version": None, "approved_closed": 0} if what == "owner" else {}))
        if new:
            events.record("factory submission blocked", "code", o["customer_id"], order=o["id"], why=why, approval="ended" if what == "owner" else "kept", factory_may_have_it=bool(o["unclear"]) or None)
            inbox.add("order_blocked", f"Order {o['id']} of {o['customer']} was approved, but it was not sent to the factory: {why}.",
                      ("Your approval has ended. If it should still go, approve it again when nothing is open." if what == "owner" else "Your approval stays. We send it when this is solved.") +
                      (" The factory did not answer an earlier try, so we ask if it already has the order." if o["unclear"] else ""), o["customer"], o["id"])


def take_back(o, why):
    """The customer stopped or doubts. An approved order that is not at the factory goes back to the owner now, not only at the next try. Returns one sentence for the owner."""
    with db.tx():
        o = get(o["id"])
        if o["state"] == "sending":
            _blocked(o, "owner", why)
            return "It was approved but it is not at the factory yet. The approval has ended, so nothing is sent. " + (
                "The factory did not answer an earlier try, so we ask if it already has the order." if o["unclear"] else "Please confirm the cancellation, or talk to the customer.")
        if o["state"] == "submitting":
            _set(o["id"], approved_for=None, approved_version=None)  # if this call does not get through, there is no second one without the owner
            return "It is being handed to the factory at this moment. We stop it if we still can, and we tell you here how it ended."
        return "The order is on hold until you decide." if o["state"] == "waiting" else "The order is already at the factory, and the factory has no cancel. Please take care of it yourself."


def _alive(o):
    """Is another running process calling the factory for this order now? Inside this process the lock already answers that."""
    if o["handing"] == str(os.getpid()) or time.time() - (o["handed_at"] or 0) > PRODUCT_LEASE:
        return False
    return task_queue._alive(o["handing"])


def _claim(order_id):
    """The gate and the mark "submitting" in one transaction. Returns the order if we may call the factory now, else None."""
    with db.tx():
        o = get(order_id)
        if o["state"] == "submitting":
            if _alive(o):
                return None
            _set(order_id, state="sending", unclear=1)  # the program ended during the call: nobody knows if the factory got it
            o = get(order_id)
        if o["state"] != "sending" or _renew(o, o["customer"]):  # a change that nobody passed on: the order is with the owner again
            return None
        what, why = gate(o)
        if what == "done":
            _set(order_id, state="placed", blocked=None)
            return None
        if what != "go":
            _blocked(o, what, why)
            return None
        _set(order_id, state="submitting", sent_version=o["approved_version"], handing=str(os.getpid()), handed_at=time.time(), blocked=None)
        return get(order_id)


def _at_factory(o, how):
    """The factory has it. That is true whatever happened meanwhile, so we write it down, and tell the owner if a stop came too late."""
    with db.tx():
        _set(o["id"], state="placed", factory_state=None, factory_note=None, sent_as=factory_id(o), unclear=0, handing=None, blocked=None)
        events.record("order placed", "delivery", o["customer_id"], order=o["id"], factory_order=factory_id(o), how=how)
        inbox_close(o, "the order is at the factory", kinds=("order_blocked",))
        now = get(o["id"])
        late = companies.blocked(o["customer"], wish_only=True) or price_problem(o) or (f"the customer changed what they want. The factory has: {version(o['id'], now['sent_version'])['text']}. They want now: {now['wants']}" if now["sent_version"] and now["sent_version"] != now["version"] else "") or ("\"Stop everything\" was switched on" if db.setting("stopped") else "") or ("you had not approved it any more" if how == "found" and not o["approved_for"] else "")
        if late:
            inbox.add("late_stop", f"Order {o['id']} is at the factory, but: {late}.", "The factory got it before the stop could reach it, and it has no cancel. Please take care of it yourself.", o["customer"], o["id"])
    if o["approval"]:
        approvals.mark_used(o["approval"])


def find_out(o):
    """We called the factory and got no answer. Ask if it has the order. Returns True if we know now."""
    with _sending:
        o = get(o["id"])
        if not o["unclear"] or o["state"] == "submitting":
            return not o["unclear"]
        said = client.order_status(factory_id(o))
        if said["state"] == "unknown":
            _set(o["id"], unclear=0, checked=time.time())
        else:
            _at_factory(o, "found")
        return True


def send(o):
    """One approved order to the factory, if the gate lets it through. Safe to call again. Returns the new state."""
    if o["unclear"] and o["state"] == "sending" and o["sent_version"] != o["version"]:  # the same number with another text would change nothing at the factory
        find_out(o)
    with _sending:
        o = _claim(o["id"]) or get(o["id"])
        if o["state"] != "submitting" or o["handing"] != str(os.getpid()):
            return o["state"]
        try:
            said = client.submit_order(order_id=factory_id(o), kind="new_product", client_name=o["customer"], request_text=version(o["id"], o["sent_version"])["text"])  # the approved version, word for word
        except BaseException:
            _set(o["id"], state="sending", unclear=1, handing=None)  # it may have arrived. The next try goes through the gate again
            raise
        if said.get("accepted") is True:
            _at_factory(o, "sent")
            return "placed"
        with db.tx():
            why = str(said.get("message") or "the factory did not say why")[:300]
            _set(o["id"], state="rejected", factory_note=why, unclear=0, handing=None)
            events.record("factory refused order", "delivery", o["customer_id"], order=o["id"], why=why)
            inbox.add("order_rejected", f"The factory did not take order {o['id']}: {why}", "The customer is told that we cannot build it. Nothing was started.", o["customer"], o["id"])
        return "rejected"


def resume():
    """Try every approved order that is not confirmed yet. If the factory does not answer, Delivery tries again later."""
    for o in every():
        if o["state"] in ("sending", "submitting"):
            try:
                send(o)
            except Exception as err:
                _set(o["id"], factory_note=f"no answer from the factory yet: {str(err)[:150]}")
                task_queue.add("delivery.send", o["customer"], payload={"order": o["id"]}, ref=o["id"], why="the factory did not answer", run_after=time.time() + 15)


def cancel(order_id):
    """The owner confirms a cancellation the customer asked for. Only before the order is at the factory: the factory has no cancel."""
    if (get(order_id) or {}).get("unclear"):
        try:
            find_out(get(order_id))
        except Exception:
            raise ValueError("the factory did not answer when we sent this order, so it may have it, and it does not answer now. Please try again later") from None
    with db.tx():
        o = get(order_id)
        if not o or o["state"] != "waiting":
            raise ValueError("only an order that still waits for you can be cancelled")
        if not companies.cancel_asked(o["customer"]):
            raise ValueError("the customer did not ask to cancel. You can refuse the order instead")
        _set(order_id, state="cancelled", decided=time.time())
        companies.cancel_done(o["customer"])
        inbox_close(o, "cancelled")
        events.record("order cancelled", "owner", o["customer_id"], order=order_id)


def build_again(order_id, yes):
    """After a failed build. Only the owner decides this."""
    with db.tx():
        o = get(order_id)
        if not o or o["state"] != "placed" or o["factory_state"] != "failed":
            raise ValueError("this build did not fail")
        if yes and companies.blocked(o["customer"], deciding=True):
            raise ValueError("not sent: " + companies.blocked(o["customer"], deciding=True))
        if yes and o["version"] != (o["sent_version"] or 1):  # they want something else now: the owner must see that text first
            _set(order_id, state="waiting", attempt=o["attempt"] + 1, factory_state=None, factory_note=None, blocked=None, approved_for=None, approved_version=None)
        elif yes:
            new = {**o, "attempt": o["attempt"] + 1}
            _set(order_id, state="sending", attempt=new["attempt"], factory_state=None, factory_note=None, blocked=None, **_approval(new, permissions.closed(o["customer"])))
        else:
            _set(order_id, state="ended")
        events.record("build again" if yes else "order ended", "owner", o["customer_id"], order=order_id)
    if yes:
        resume()


def status(o):
    """The true state in one sentence. Everyone uses these words: the reply, the checker and the letters."""
    if o["state"] == "waiting":
        return "It is with the owner, waiting for approval." if o["attempt"] == 1 else "The first build failed. A new build waits for the owner's approval."
    if o["state"] in ("sending", "submitting"):
        return "The owner approved it. It is not at our factory yet." if o["attempt"] == 1 else "The first build failed. The owner approved a new build, and it is not at our factory yet."
    if o["state"] == "placed":
        f = o["factory_state"]
        if f == "failed":
            return "It was placed, but the build failed. Your app is not released. The owner has been told and decides what happens next."
        if f == "live":
            return "Your app is live."
        if f == "queued":
            return "It is placed and waits for its turn at the factory. It is not ready yet."
        if f:
            return "It is placed, and the app is being built. It is not ready yet."
        return "It is placed."
    return {"refused": "The owner did not take this order.", "cancelled": "It is cancelled, as your company asked.", "rejected": "It was not accepted: our factory cannot build it.",
            "ended": "The build failed, and the owner decided not to build it again."}[o["state"]]


def news(o, unit):
    """(id, text) of the letter for this state, or None. The id makes sure each piece of news is sent once."""
    key = f"order-{o['id']}"
    if o["state"] == "placed":
        f, n = o["factory_state"], o["attempt"]
        if f == "failed":
            return f"{key}-failed-{n}", f"I have bad news about your order {o['id']}: the build failed, so your app is not released. The owner has been told and decides what happens next."
        if f == "live":
            return f"{key}-live", f"Good news: your app from order {o['id']} is live."
        late = companies.blocked(o["customer"], wish_only=True)
        if price_open(o):
            return (key if n == 1 else f"{key}-again-{n}"), f"Your order {o['id']} reached our factory before your message about the price. The owner knows, and will take care of it."
        if not late and o["sent_version"] and o["sent_version"] != o["version"] and o["wants"] != version(o["id"], o["sent_version"])["text"]:
            return (key if n == 1 else f"{key}-again-{n}"), f"Your order {o['id']} reached our factory before your last change, so it has the earlier version. The owner knows, and will take care of it."
        if late:  # the stop came while it was being handed over: the truth, and no good news
            return (key if n == 1 else f"{key}-again-{n}"), f"Your order {o['id']} reached our factory before we could stop it. The owner knows that you want to stop, and will take care of it."
        return (key, f"Good news: your order is placed. Order {o['id']}, {unit}, {o['price']} USD.") if n == 1 else (f"{key}-again-{n}", f"The owner decided to build your app again. Order {o['id']} is placed for a new build.")
    text = {"refused": "I am sorry, the owner cannot take your order right now.", "cancelled": f"Your order {o['id']} is cancelled, as your company asked.",
            "rejected": f"I am sorry, our factory cannot build order {o['id']}, so nothing was started.", "ended": f"The owner decided not to build order {o['id']} again. It has ended."}.get(o["state"])
    return (key if o["state"] == "refused" else f"{key}-{o['state']}", text) if text else None


def note(customer, product):
    o = current(customer, product)
    if not o:
        last = (_mine(customer, product) or [None])[-1]
        return "This customer has no order." + (f" The company's last order {last['id']} is over. {status(last)}" if last else "")
    price = f"{o['price']} USD"
    if o["customer"] != customers.clean(customer):
        return (f"A colleague of this customer already ordered the pilot: {o['id']} at {price}. {status(o)} "
                "It is not this customer's own order. One pilot per company: do not place another.")
    if price_open(o):
        return f"This customer's pilot order is {o['id']}. They do not accept the price of {price}, so the order is on hold. Nothing is built before we agree on the price. Do not place another order."
    return f"This customer's pilot order is {o['id']} at {price}. {status(o)} Only one pilot at a time: do not place another."
