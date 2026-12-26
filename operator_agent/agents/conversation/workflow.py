"""The Conversation agent's workflow, a LangGraph subgraph. One run answers everything one customer is waiting for, in one reply.

collect -> understand -> act_on_it -> (silent)
                             +-> read -> form -> write -> send -> done, or back to collect if something changed meanwhile

A stop, an opt-out or a cancellation is acted on in act_on_it: before the form, the sales reply and any order.
After each step LangGraph saves the desk, so a restart goes on from there and asks no AI twice.
"""
import json

import yaml
from langgraph.graph import END, START, StateGraph

from operator_agent import live, steps, trace
from operator_agent.agents.conversation import checker, companies, reading, salesperson
from operator_agent.agents.conversation.intent import meaning as intent
from operator_agent.agents.delivery import orders
from operator_agent.graph.state import Work, result
from operator_agent.orchestration import doors, events
from operator_agent.persistence import chats, customers, database as db
from operator_agent.policies import approvals, enforcement, inbox, permissions, requests

WRITES = 3  # we write a reply at most this many times, if something changes meanwhile
PRODUCT = "delivery-harness"


class KeepsChanging(RuntimeError):
    """The next try starts from the beginning."""


def _who(s):
    return customers.by_id(s["task"]["customer_id"])["email"]


def earlier(who):
    """The chat so far. Messages still waiting are left out: they are what we are about to answer."""
    return [{"role": "user" if m["from"] == "customer" else "assistant", "content": m["text"]}
            for m in chats.everything(who) if m.get("answered") is not False]


def facts(who):
    """Everything a reply depends on, except the chat: price, approval, the owner's answers, the order. Plain JSON, so it can be saved and compared."""
    q, o = requests.last(who), orders.current(who, PRODUCT)
    return json.loads(json.dumps([approvals.card_for(salesperson.CARD.read_text(), who, PRODUCT),
                                  q and q["state"] != "waiting" and q["id"], o and [o["id"], o["state"], o["factory_state"], o["price"], bool(orders.price_open(o))]], default=str))


def unread(who, ids, text, err):
    """An AI failed before we understood this message. It stays saved, the owner sees it, and nothing goes out or gets ordered meanwhile."""
    inbox.add("unread", text, f"our AI could not read it ({str(err)[:150]})", who, holds=True, message_ids=ids)


def collect(s):
    who, tries = _who(s), s.get("desk", {}).get("tries", 0)
    enforcement.running()
    if tries >= WRITES:
        steps.show(who, "guard OUT", f"still changing after {WRITES} tries: nothing sent")
        raise KeepsChanging("things kept changing while we wrote, so nothing was sent. We try again.")
    todo = chats.waiting(who)
    if permissions.closed(who) or inbox.too_long(who):  # we may not write to them. We still read what is new: it can be a stop or a cancellation
        todo = companies.not_understood(who)
        if not todo:
            return result("waiting_for_owner", "we may not write to this customer", reply="", order=None, waiting_for_owner=True)
    if not todo:
        return result("nothing_to_do", "every message is answered already", reply="", duplicate=True)
    lost = [m for m in todo if not doors.agent_for(m.get("door", "customer_reply"))]
    for m in lost:  # the door was taken off the list after we saved the message
        doors.hold(m["door"], who, m["id"], m["text"])
    if lost:
        return result("waiting_for_owner", "a message came through a door that nobody handles", reply="", held=True)
    ids = [m["id"] for m in todo]
    trace.start(who, "customer_reply", ids)
    last = next((m["content"] for m in earlier(who)[::-1] if m["role"] == "assistant"), "")
    return {"desk": {"tries": tries + 1, "ids": ids, "letter": "\n\n".join(m["text"] for m in todo), "last": last}}


def understand(s):
    who, d = _who(s), s["desk"]
    try:
        wish = intent.understand(who, d["ids"], d["letter"], d["last"])
    except Exception as err:
        unread(who, d["ids"], d["letter"], err)
        raise
    return {"desk": {**d, "contact": wish.contact, "wish": wish.model_dump(mode="json")}}


def act_on_it(s):
    """Code only. The wish is acted on now, whatever happens to the other AIs later."""
    who, d = _who(s), s["desk"]
    wish = intent.Decision.model_validate(d["wish"])
    with db.tx():
        signals = companies.apply(who, d["ids"], wish.signals)
        price = orders.about_price(who, d["ids"], d["letter"], d["last"], signals)
    if wish.signals.get("override"):
        events.record("asked to skip a rule", "conversation", who, quote=wish.signals["override"], did="ignored")
    if wish.reviewer_failed and wish.contact == "open":
        inbox.add("no_second_opinion", d["letter"], "the second AI did not answer, so this message was read only once. Orders wait until you have looked", who, holds=True, message_ids=d["ids"])
    elif wish.second and (signals.get("go_on") or signals.get("order_yes") or signals.get("stop_work")):  # both AIs now agree on what they want
        inbox.close_all("no_second_opinion", who, "a later message was clear to both agents")
    if permissions.closed(who) or inbox.too_long(who):
        if orders.current(who, PRODUCT):  # we stay silent, but the message can also change what we are about to build
            try:
                companies.fill(who, d["ids"], d["letter"], {}, d["last"], signals)
            except Exception as err:
                unread(who, d["ids"], d["letter"], err)
                raise
        return quiet(who, d["ids"], d["letter"], wish)
    return {"desk": {**d, "signals": signals, "price": price}}


def quiet(who, ids, letter, wish):
    """We write nothing. A confirmed opt-out is finished. Everything else stays open for the owner."""
    inbox.close_all("unread", who, "it is understood now")
    companies.deliver(who)
    stopped = wish.contact == "stopped"
    if stopped:
        chats.close(who, ids)
        text = "no contact: we stay silent"
    elif permissions.closed(who) in ("stopped", "paused") and not any(i["customer"] == who and i["ref"] == "+".join(ids) for i in inbox.open_items("opt_out")) and not (wish.contact == "paused" and wish.until):
        now = permissions.get(who)
        text = f"they wrote again {'after \"no more messages\"' if now['contact'] == 'stopped' else 'during their pause'}: silent until the owner allows contact"
        inbox.add("after_optout", letter, (f"They asked for no messages before {now['until']}" if now["until"] else "They asked for no more messages before") + f": \"{(now['text'] or '')[:200]}\". Only you can allow contact {'earlier' if now['until'] else 'again'}.", who,
                  message_ids=ids, rules=[r["ref"] for r in permissions.rules(who)], until=now["until"])
    elif permissions.closed(who) == "paused":
        text = f"silent until {permissions.get(who)['until']}, as they asked"
    else:
        text = "silent until the owner has looked"
    live.show("DECIDED", text, who)
    live.show("AGENT", "(silent)", who)
    steps.show(who, "sent to customer", f"(nothing: {text})")
    trace.write(who, "answered" if stopped else "waits for the owner", agent="intent", did="no contact" if stopped else "silent", why=wish.why)
    more = {} if stopped else {"waiting_for_owner": True}
    return result("done" if stopped else "waiting_for_owner", text, reply="", order=None, **more)


def read(s):
    d = s["desk"]
    return {"desk": {**d, "read": reading.read(_who(s), d["ids"], d["letter"])}}


def form(s):
    who, d = _who(s), s["desk"]
    try:
        signals = companies.fill(who, d["ids"], d["letter"], d["read"], d["last"], d["signals"])
    except Exception as err:
        unread(who, d["ids"], d["letter"], err)
        raise
    inbox.close_all("unread", who, "it is understood now")
    return {"desk": {**d, "signals": signals}}


def write(s):
    who, d = _who(s), s["desk"]
    enforcement.check("conversation", "write_reply", who)
    plan = companies.plan(who, d["signals"], d["read"], d.get("price"))
    waited = permissions.pause_was(who, d["ids"])
    waited = f"(They asked us not to write before {waited}. That day has come, so this is our first answer. Do not say that you will wait.)" if waited else ""
    notes = "\n\n".join(t for t in (reading.notes(d["read"]), plan["notes"], waited) if t)
    before = facts(who)
    steps.show(who, "context builder", f"{len(d['ids'])} new message(s), price {yaml.safe_load(before[0][0])['price']['amount']}, order {before[2]}")
    out = salesperson.reply(d["letter"], earlier(who), who, notes, plan)
    if out.get("writer_says_stop"):
        wish = intent.writer_says_stop(who, d["ids"], d["letter"], d["last"], intent.Decision.model_validate(d["wish"]))
        if permissions.closed(who):
            return quiet(who, d["ids"], d["letter"], wish)
    if out.get("asked_owner") and checker.PRICE.search(out["asked_owner"]):  # the writer heard a price wish that the intent agents missed: the order waits, and send() writes this reply again
        orders.price_refused(who, d["ids"], d["letter"], None, only_new=True)
    keep = {k: out.get(k) for k in ("text", "order", "told", "question", "asked_owner", "removed", "stop")}
    return {"desk": {**d, "plan": plan, "before": before, "out": keep}}


def send(s):
    """Look once more, then send. The order is passed on first: both have numbers, so a crash in between repeats nothing."""
    who, d = _who(s), s["desk"]
    ids, out, plan = d["ids"], d["out"], d["plan"]
    again = "a price, approval or order changed while we wrote" if facts(who) != d["before"] else \
        "a new message arrived while we wrote" if [m["id"] for m in chats.waiting(who)] != ids else \
        "contact was closed while we wrote" if permissions.closed(who) else ""
    if again:
        steps.show(who, "guard OUT", f"{again}: throw away, write again")
        trace.write(who, "thrown away", why=again)
        return {"desk": {**d, "out": None}}
    enforcement.check("conversation", "write_reply", who)
    if out["order"]:
        enforcement.check("conversation", "pass_order_to_owner", who)
        if not orders.place(who, PRODUCT, str(out["order"]), [*chats.told(who), *out["told"], *companies.answers(who)]):
            have = orders.current(who, PRODUCT)
            if not have or have["customer"] != who:  # something stopped the order after the reply was written: the reply is not true any more
                steps.show(who, "guard OUT", "the order could not be passed on: throw the reply away, write again")
                return {"desk": {**d, "out": None}}
    if not chats.answered(who, ids, out["text"], False, out["told"]):
        enforcement.running()
        return {"desk": {**d, "out": None}}
    companies.sent(who, plan, out)
    _qualified(who)
    held = companies.blocked(who)
    live.show("DECIDED", "; ".join(t for t in ("answer", f"order: {out['order'][:80]}" if out["order"] else "", f"on hold: {held}" if held else "",
                                              f"asked our owner: {out['asked_owner'][:80]}" if out.get("asked_owner") else "", f"removed {len(out.get('removed') or [])} sentence(s)" if out.get("removed") else "") if t), who)
    live.show("AGENT", out["text"], who)
    steps.show(who, "sent to customer", out["text"])
    trace.write(who, "answered", agent="conversation", did="reply", result=out["text"], order=out["order"], asked_owner=out.get("asked_owner"), question=out.get("question") or None, removed=out.get("removed"))
    return result("done", "answered", reply=out["text"], order=out["order"])


def _qualified(who):
    """Tell the Lead once, when we know everything the goal asks for."""
    from operator_agent.agents.lead import goal
    c = companies.get(who)
    if not c.get("qualified") and companies.qualified(who, goal.load()["qualified_when"]):
        companies.mark_qualified(who)


def finished(next_step):
    return lambda s: END if s.get("result") else next_step


def build():
    g = StateGraph(Work)
    for step in (collect, understand, act_on_it, read, form, write, send):
        g.add_node(step.__name__, step)
    g.add_edge(START, "collect")
    g.add_conditional_edges("collect", finished("understand"), ["understand", END])
    g.add_edge("understand", "act_on_it")
    g.add_conditional_edges("act_on_it", finished("read"), ["read", END])
    g.add_edge("read", "form")
    g.add_edge("form", "write")
    g.add_conditional_edges("write", finished("send"), ["send", END])
    g.add_conditional_edges("send", finished("collect"), ["collect", END])
    return g.compile()
