"""The Delivery agent. It takes an approved order to the Software Factory, asks how it goes, and makes sure the customer hears what really happened.

delivery.send:   approved -> factory. The same number again is the same order.
delivery.check:  ask the factory -> did something change? -> tell the customer in fixed words -> after a failure: explain it to the owner.
The AI only helps with the last part: it puts the factory's note in plain words for the owner. It never tells a customer anything.
"""
import time

from langgraph.graph import END, START, StateGraph

from operator_agent import trace
from operator_agent.agents import cards
from operator_agent.agents.conversation import companies
from operator_agent.agents.conversation.reading import parse
from operator_agent.agents.delivery import orders
from operator_agent.factory import client
from operator_agent.graph.state import AskOwner, Work, result
from operator_agent.orchestration import events
from operator_agent.persistence import chats, database as db
from operator_agent.policies import enforcement

CARD = cards.load("delivery")


def _order(s):
    return orders.get(s["task"]["payload"]["order"])


def hand_over(s):
    """Only an order the owner approved is in the state "sending"."""
    o = _order(s)
    if o["state"] not in ("sending", "submitting"):
        return result("nothing_to_do", f"order {o['id']} is {o['state']}")
    enforcement.check("delivery", "send_order", o["customer"], approved=True)
    now = orders.send(o)  # goes through orders.gate(), directly before the call
    if now not in ("placed", "rejected"):
        return result("nothing_to_do", f"order {o['id']} was not sent to the factory. The owner sees why", order=o["id"], state=now)
    enforcement.check("delivery", "tell_order_news")
    chats.tell_answers()
    return result("done", f"order {o['id']}: the factory said {'yes' if now == 'placed' else 'no'}", order=o["id"], state=now)


def ask_factory(s):
    o = _order(s)
    if o["unclear"]:  # we called the factory and got no answer
        enforcement.check("delivery", "check_order", o["customer"])
        orders.find_out(o)
        chats.tell_answers()
        return result("done", f"order {o['id']}: the factory {'has it' if orders.get(o['id'])['state'] == 'placed' else 'does not have it'}", order=o["id"])
    if o["state"] != "placed" or o["factory_state"] in ("live", "failed"):
        return result("nothing_to_do", f"order {o['id']} needs no check")
    enforcement.check("delivery", "check_order", o["customer"])
    said = client.order_status(orders.factory_id(o))
    return {"desk": {"said": {k: str(v)[:500] for k, v in said.items()}, "attempt": o["attempt"]}}


def compare(s):
    """Save the factory's words exactly. Only a new state is news."""
    o, said = _order(s), s["desk"]["said"]
    if o["state"] != "placed" or o["attempt"] != s["desk"]["attempt"]:
        return result("nothing_to_do", "the order changed while we asked")
    if said["state"] == "unknown":  # the factory lost it, or never got it: send it again with the same number
        with db.tx():
            orders._set(o["id"], state="sending", sent_as=None, checked=time.time())
            events.record("factory does not know order", "delivery", o["customer"], order=o["id"])
        return result("done", f"order {o['id']} is unknown at the factory, it is sent again", order=o["id"])
    new = said["state"] != o["factory_state"]
    with db.tx():
        orders._set(o["id"], factory_state=said["state"], factory_note=said.get("note") or said.get("stage"), release=said.get("release"), checked=time.time())
        if new:
            events.record({"failed": "build failed", "live": "app live"}.get(said["state"], "factory news"), "delivery", o["customer"], order=o["id"], state=said["state"], note=said.get("note"), release=said.get("release"))
    if not new:
        return result("done", f"order {o['id']}: still {said['state']}", order=o["id"], state=said["state"])
    return {}


def tell_customer(s):
    """Fixed words from orders.news(). If we may not write to this person, nothing goes out, and the order record is still right."""
    o = _order(s)
    enforcement.check("delivery", "tell_order_news")
    chats.tell_answers()
    if o["factory_state"] != "failed":
        return result("done", f"order {o['id']} is {o['factory_state']}", order=o["id"], state=o["factory_state"])
    return {}


def explain(s):
    """For the owner: what failed, in plain words, and what the agent would do. If the AI fails, the owner gets the factory's own note."""
    o = _order(s)
    note, advice, plain = o["factory_note"] or "no reason given", "no advice", ""
    try:
        said = parse(cards.ask(CARD, [{"role": "user", "content": CARD["job"].format(order=o["wants"][:1500], note=note, tries=o["attempt"])}], o["customer"])["text"])
        plain, advice = str(said["plain"])[:400], {"build_again": "build it again", "talk_first": "talk to the customer first", "end": "end the order"}[said["advice"]]
    except Exception as err:
        trace.write(o["customer"], "explanation failed", agent="delivery", why=str(err)[:200])
    blocked = companies.blocked(o["customer"], deciding=True)
    text = f"Order {o['id']} for {o['customer']}: build {o['attempt']} failed.\nThe factory says: \"{note}\"" + (f"\nIn plain words (written by the Delivery agent): {plain}" if plain else "") + f"\nIts advice: {advice}." + (f"\nA new build is not possible now: {blocked}" if blocked else "")
    return result("waiting_for_owner", f"order {o['id']}: the build failed, the owner decides", AskOwner(kind="build_failed", text=text, why="Only you decide if we build again.", ref=o["id"], data={"advice": advice}),
                  order=o["id"], state="failed")


def build():
    g = StateGraph(Work)
    for step in (hand_over, ask_factory, compare, tell_customer, explain):
        g.add_node(step.__name__, step)
    done = lambda following: (lambda s: END if s.get("result") else following)
    g.add_conditional_edges(START, lambda s: "hand_over" if s["task"]["kind"] == "delivery.send" else "ask_factory", ["hand_over", "ask_factory"])
    g.add_edge("hand_over", END)
    g.add_conditional_edges("ask_factory", done("compare"), ["compare", END])
    g.add_conditional_edges("compare", done("tell_customer"), ["tell_customer", END])
    g.add_conditional_edges("tell_customer", done("explain"), ["explain", END])
    g.add_edge("explain", END)
    return g.compile()
