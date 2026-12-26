"""The saved chat with each customer: one record per customer, never mixed. And the letters that bring them the owner's or the factory's answer.

Every message to a customer goes through add() or answered(). Both refuse if we may not write to this person (policies/permissions.py),
if one of their messages is still unread, or if the stop switch is on. Nothing is deleted.
"""
import json
import threading
import time
from contextlib import contextmanager

import yaml

from operator_agent.orchestration import events
from operator_agent.persistence import customers, database as db, memory
from operator_agent.policies import approvals, inbox, permissions, requests

_lock = threading.Lock()
_turns = {}


def _chat(customer):
    c = customers.find(customer)
    r = db.row("SELECT data FROM chats WHERE customer_id=?", c["id"]) if c else None
    return json.loads(r["data"]) if r else {"now": [], "old": []}


@contextmanager
def _edit(customer):
    with db.tx():
        cid, chat = customers.ensure(customer)["id"], _chat(customer)
        yield chat
        db.run("INSERT INTO chats VALUES (?,?) ON CONFLICT(customer_id) DO UPDATE SET data=excluded.data", cid, json.dumps(chat, ensure_ascii=False))


def _messages(chat):
    return [m for c in [*chat["old"], chat["now"]] for m in c]


def get(customer):
    return _chat(customer)["now"]


def everything(customer):
    """All we ever said to each other, older chats too. This is how the salesperson remembers a returning customer."""
    return _messages(_chat(customer))


def stopped(customer):
    return permissions.closed(customer) == "stopped"


def contact_held(customer):
    """They may have asked for no more messages. Nothing goes out until the owner has looked. Returns {ids, text, why} or None."""
    p = permissions.get(customer)
    return {"ids": p["message_ids"], "text": p["text"], "why": p["why"]} if p["contact"] in ("checking", "held", "paused") else None


def held_contacts():
    return [{"customer": p["email"], "ids": p["message_ids"], "text": p["text"], "why": p["why"], "rules": p["rules"]} for p in permissions.listed("held", "paused")]


def no_offers(customer, set_it=False):
    """Does this customer want no offers? add() refuses every message marked as an offer. Normal messages go out."""
    return permissions.no_offers(customer, set_it)


def silent_because(customer):
    """Why nothing may go out to this person right now, or None."""
    return ("stop switch" if db.setting("stopped") else None) or permissions.closed(customer) or ("unread message" if inbox.unread(customer) else None)


def turn(customer):
    """One worker per company: `with turn(who):` makes the next message wait until this one is answered."""
    with _lock:
        return _turns.setdefault(customers.company_of(customer), threading.Lock())


def receive(customer, message_id, text, door="customer_reply", too_long=False):
    """Save the whole message BEFORE any work starts, so a crash cannot lose it. A second copy is not saved again. Returns True if it is new.
    too_long: no AI reads it. The owner does. Until then this person hears nothing and their company's orders wait. All of that is saved together."""
    from operator_agent.agents.delivery import orders
    with _edit(customer) as chat:
        have = next((m for m in _messages(chat) if m.get("id") == message_id), None)
        if have and have["text"] != text:  # never call a new message "already received"
            raise ValueError("this message number was already used for another message. Send it again with a new number")
        if have or message_id in chat.get("seen", []):
            return False
        chat["now"].append({"id": message_id, "from": "customer", "text": text, "answered": "owner reads it" if too_long else False, "door": door, "at": time.time()})
        events.record("customer message received", "customer", customer, message=message_id, characters=len(text), door=door)
        if too_long:
            why = f"it has {len(text):,} characters, too many for our AI, so nobody has read it yet"
            permissions.hold(customer, [message_id], text, why)
            inbox.add("too_long", f"{text[:1500]}\n\n[... {len(text) - 3000:,} more characters: open the whole message ...]\n\n{text[-1500:]}", f"Please read it: {why}. It can ask us to stop or to cancel. Until then we write nothing to them and their order waits.",
                      customer, message_id, holds=True, message_ids=[message_id], characters=len(text))
            events.record("message held", "code", customer, message=message_id, why=why)
            orders.end_approval(customer, "they sent a long message that nobody has read yet. It can change or cancel this order")
        return True


def message(customer, message_id):
    """One message, complete, exactly as it came in."""
    return next((m for m in everything(customer) if m.get("id") == message_id), None)


def owner_took_care(customer, ids, lift=True):
    """The owner says what this message means (page.py). It ends only the silence that this message caused. If the same message also waits as a possible opt-out, that box decides."""
    with _edit(customer) as chat:
        _mark(chat, ids)
    asked = {i["ref"] for i in inbox.open_items("opt_out") if i["customer"] == customers.clean(customer)}
    mine = [r["ref"] for r in permissions.rules(customer) if r["message_ids"] and set(r["message_ids"]) <= set(ids) and r["kind"] != "stopped" and r["ref"] not in asked]
    if lift and mine:
        permissions.end(customer, mine, "the owner read the message")


def waiting(customer):
    """Messages this customer sent that we have not answered yet, oldest first. A message that only the owner can read is not in this list."""
    return [m for m in everything(customer) if m.get("answered") is False]


def unfinished():
    """Customers with a message a crash left unanswered."""
    return [c["email"] for c in customers.every() if waiting(c["email"])]


def reading(customer, ids):
    """What the readers found in these letters, or None if nobody has read them yet."""
    return next((r for r in _chat(customer).get("readings", []) if r["ids"] == list(ids)), None)


def save_reading(customer, reading):
    """Saved before the reply is written, so a crash does not make us read the same letter again."""
    with _edit(customer) as chat:
        chat.setdefault("readings", []).append(reading)


def _remembered(customer, key, last):
    c = customers.find(customer)
    return [m["value"] for m in memory.recall("customer", c["id"], key, last)] if c else []


def told(customer):
    """Short list of what the customer told us about themselves, newest last. Their words: never proof of anything about us."""
    return _remembered(customer, "told", 50)


def promised(customer):
    """What we told this customer we do or will do. Kept apart, so a long chat cannot lose it."""
    return _remembered(customer, "promised", 20)


def _keep(customer, key, texts, source):
    """Returns the ones that are new."""
    return [t for t in texts if memory.remember("customer", customers.ensure(customer)["id"], key, t, source)]


def _mark(chat, ids):
    for m in _messages(chat):
        if m.get("id") in ids:
            m["answered"] = True


def reopen(customer, ids):
    """We closed these because they looked like "no more messages". The owner says they were not."""
    with _edit(customer) as chat:
        for m in _messages(chat):
            if m.get("id") in ids and m["from"] == "customer" and m.get("answered") is True:
                m["answered"] = False


def close(customer, ids, told=()):
    """These messages need no reply any more: they asked for silence, or the owner took care of it."""
    with _edit(customer) as chat:
        _mark(chat, ids)
        _keep(customer, "told", told, "message " + "+".join(ids))


def answered(customer, ids, reply, stop, told=()):
    """The reply and the "answered" marks are saved in one write: after a crash we have both or neither.
    Returns False and saves nothing if another message arrived since we started writing, or if we may not write to them now."""
    from operator_agent.agents.conversation import package
    from operator_agent.agents.delivery import orders
    if stop:
        permissions.stop(customer, "customer", "they asked for no more messages", ids=ids)
        close(customer, ids, told)
        return True
    with _edit(customer) as chat:
        if any(m.get("answered") is False and m["id"] not in ids for m in _messages(chat)) or silent_because(customer):
            return False
        _mark(chat, ids)
        chat["now"].append({"from": "sales", "text": reply, "at": time.time()})
        events.record("customer reply sent", "conversation", customer, answers=list(ids), characters=len(reply))
        _keep(customer, "promised", package.promises(reply), "our reply to " + "+".join(ids))
        new = _keep(customer, "told", told, "message " + "+".join(ids))
        if new:
            orders.renew(customer, ids, told=new)  # the writer can hear a change that the form filler missed
        return True


def heard(customer, text, reply, mid=None):
    """You picked one of the 5 tries on the page. An empty reply (they said stop) saves only their words."""
    theirs = {"from": "customer", "text": text, **({"id": mid, "answered": True} if mid else {})}
    add(customer, theirs) if not reply else add(customer, theirs, {"from": "sales", "text": reply})


def add(customer, *messages):
    """A message with an id is added only once, even if we try again after a crash. Returns how many were added."""
    done = 0
    with _edit(customer) as chat:
        have = {m.get("id") for m in _messages(chat) if m.get("id")} | set(chat.get("not_sent", []))
        for m in messages:
            if m.get("id") in have:
                continue
            why = m["from"] == "sales" and (silent_because(customer) or (m.get("kind") == "offer" and no_offers(customer) and "no offers"))
            if why:  # with an id it is tried again later, but never after "no more messages": that letter is gone for good
                if why == "stopped" and m.get("id"):
                    chat.setdefault("not_sent", []).append(m["id"])
                continue
            chat["now"].append({"at": time.time(), **m})
            if m["from"] == "sales":
                events.record("letter sent", "code", customer, letter=m.get("id"), about=m.get("kind"))
            done += 1
    return done


def new(customer):
    with _edit(customer) as chat:
        if chat["now"]:
            chat["old"].append(chat["now"])
        chat["now"] = []


def tell_answers():
    """Write to every customer whose question the owner or the factory answered. Fixed words, no AI: the facts cannot be wrong."""
    from operator_agent.agents.conversation import salesperson
    from operator_agent.agents.delivery import orders
    card = yaml.safe_load(approvals.list_card(salesperson.CARD.read_text()))
    letter = lambda text: f"Hello,\n\n{text}\n\n{card['sign_emails_as']}"
    for o in orders.every():
        news = orders.news(o, card["price"]["unit"])
        if news:
            add(o["customer"], {"id": news[0], "from": "sales", "text": letter(news[1])})
    for r in requests.every():
        if r["state"] == "approved":
            a = next((a for a in yaml.safe_load(approvals.LIST.read_text())["approvals"] or [] if a["id"] == r["approval"]), None)
            if not a:
                continue
            text = (f"The owner answered your request: yes. Your price is {a['price']} USD for {card['price']['unit']}, "
                    f"until {a['ends_on']}. Would you like to go ahead?")
        elif r["state"] == "refused":
            text = (f"The owner answered your request: no, we cannot offer a special price. The price is "
                    f"{card['price']['amount']} USD for {card['price']['unit']}. Would you like to go ahead at this price?")
        else:
            continue
        add(r["customer"], {"id": f"answer-{r['id']}", "from": "sales", "text": letter(text)})
