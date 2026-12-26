"""The Outreach agent. The first letter to a researched company, and a reminder when someone is silent.

outreach.first:      the AI writes the opening about THEIR problem. Every sentence about us is copied from the product card. Then the owner reads it.
outreach.send:       sends exactly the letter the owner approved, once.
outreach.follow_up:  the owner's fixed reminder, at most a few times.
A yes from the owner can be old when the letter goes out. So why_not_now() looks at the person again directly before sending, in the same database transaction.
A cold letter is only for someone who never wrote to us. A reminder is only for someone who never answered: when a customer who talked to us goes silent, the Lead shows it
to the owner, because the reason can be in their own words ("we are away until March").
"""
import re
import time

import yaml
from langgraph.graph import END, START, StateGraph

from operator_agent.agents import cards
from operator_agent.agents.conversation import checker, companies, salesperson
from operator_agent.agents.conversation.reading import parse
from operator_agent.agents.delivery import orders
from operator_agent.graph.state import AskOwner, Work, result
from operator_agent.orchestration import events, task_queue
from operator_agent.persistence import chats, customers, database as db, memory
from operator_agent.policies import approvals, enforcement, inbox, permissions

CARD, NUMBERS = cards.load("outreach"), enforcement.NUMBERS
QUESTION = "May I ask you two or three short questions about how you handle this today?"
WAY_OUT = "If you do not want messages from us, just tell me and we will not write again."
REMINDER = "I wrote to you a few days ago and I do not want to be a bother, so only a short question: is this still interesting for you?"
ABOUT_US = re.compile(r"\b(we|us|our|ours|i|my|me|app|pilot|product|service|solution|tool|guarantee\w*|promise\w*)\b", re.I)


def may_start(who):
    """A researched person nobody wrote to yet, at a company that is not talking to us already."""
    c = customers.find(who)
    asked = db.row("SELECT 1 AS x FROM inbox WHERE kind='first_letter' AND customer_id=?", c["id"])  # also if the owner said no: we do not ask twice
    return c["source"] == "research" and not asked and not permissions.closed(who) and not permissions.no_offers(who) and not any(chats.everything(p["email"]) for p in customers.colleagues(who))


def why_not_now(who, approved=None):
    """Why no selling letter may go to this person at this moment, or ''. approved: the owner's item (a first letter, or a reminder to someone who talked to us before)."""
    talk, company = chats.everything(who), companies.get(who)
    if permissions.closed(who):
        return "contact is closed: they want no messages, or may want none"
    if inbox.unread(who) or companies.not_understood(who):
        return "a message from them is not read yet"
    if permissions.no_offers(who):
        return "they want no offers"
    if company.get("declined"):
        return "they said no to the offer"
    if company["paused"] or company.get("doubt"):
        return "they asked us to stop or to wait"
    if orders.current(who, "delivery-harness"):
        return "they have an order already"
    if any(m["from"] == "customer" for m in talk) and not (approved and approved["kind"] == "silent_customer" and approved["created"] > max(m.get("at") or 0 for m in talk if m["from"] == "customer")):
        return "they wrote to us, so this is a conversation now"
    if approved and approved["kind"] == "first_letter":
        if any(m["from"] == "customer" for p in customers.colleagues(who) for m in chats.everything(p["email"])):
            return "a colleague of theirs talks to us already"
        if approved["data"].get("product_version") not in (None, _card()["version"]):
            return "the product card changed after this letter was written"
        if time.time() - approved["created"] > NUMBERS["first_letter_valid_days"] * 86400:
            return f"the letter is older than {NUMBERS['first_letter_valid_days']} days"
    return ""


def _reminders(talk):
    """Reminders since they last wrote."""
    return [m for m in talk[max([i for i, m in enumerate(talk) if m["from"] == "customer"], default=-1) + 1:] if str(m.get("id", "")).startswith("reminder-")]


def _silent(who):
    talk = chats.everything(who)
    return bool(talk and talk[-1]["from"] == "sales" and talk[-1].get("at") and time.time() - talk[-1]["at"] >= NUMBERS["follow_up_after_days"] * 86400 and len(_reminders(talk)) < NUMBERS["max_follow_ups"])


def follow_ups_due():
    """Never answered, silent for some days after our letter, and nothing says that we should leave them alone."""
    return [c["email"] for c in customers.every() if _silent(c["email"]) and not why_not_now(c["email"])]


def silent_customers():
    """They talked to us, we wrote last, and then nothing for some days. The owner decides about a reminder."""
    out = []
    for c in customers.every():
        who = c["email"]
        if any(m["from"] == "customer" for m in chats.everything(who)) and _silent(who) and not why_not_now(who, {"kind": "silent_customer", "created": time.time(), "data": {}}):
            out.append(who)
    return out


def _who(s):
    return customers.by_id(s["task"]["customer_id"])["email"]


def _item(s):
    """The owner's yes for this letter, if it needs one."""
    i = inbox.get(s["task"]["payload"].get("item") or 0)
    return i if i and i["state"] == "closed" and i["answer"] in ("send", "remind") and i["customer"] == _who(s) else None


def _not_sent(who, what, why):
    """Nothing went out. If they wrote to us, the Conversation agent has them: make sure that their message is on the list."""
    events.record("letter not sent", "outreach", who, about=what, why=why)
    if chats.waiting(who) and not chats.silent_because(who):
        task_queue.add("conversation.reply", who, why="they wrote to us", by="outreach")
    return result("nothing_to_do", f"{what} not sent: {why}", reason=why)


def _card():
    return yaml.safe_load(approvals.list_card(salesperson.CARD.read_text()))


def look(s):
    who, kind = _who(s), s["task"]["kind"]
    enforcement.running()
    if kind == "outreach.first" and not may_start(who):
        return result("nothing_to_do", "a first letter is not allowed or not needed any more")
    if kind == "outreach.follow_up" and (not _silent(who) or why_not_now(who, _item(s))):
        return _not_sent(who, "reminder", why_not_now(who, _item(s)) or "they are not silent, or got enough reminders")
    return {}


def draft(s):
    who = _who(s)
    company, card = customers.domain_of(who), _card()  # what Research read on their public page
    facts = [m["value"] for m in memory.recall("company", company, "problem") + memory.recall("company", company, "fact")]
    learned = [m["value"] for m in memory.recall("business", "outreach", "owner said no", last=5)]
    ask = CARD["job"].format(facts="\n".join("- " + f for f in facts), claims="\n".join(f"{i}. {' '.join(c['say'].split())}" for i, c in enumerate(card["we_can_say"], 1)),
                             note="\n".join("- " + x for x in learned) or "- nothing yet")
    said = parse(cards.ask(CARD, [{"role": "user", "content": ask}], who)["text"])
    return {"desk": {"facts": facts, "opening": str(said["opening"]), "claims": [n for n in said.get("claims") or [] if type(n) is int and 1 <= n <= len(card["we_can_say"])][:2]}}


def compose(s):
    """Only sentences about them may come from the AI. A number must be in the research. The rest is the product card, word for word."""
    d, card, who = s["desk"], _card(), _who(s)
    known, keep, removed = " ".join(d["facts"]), [], []
    for line in re.split(r"(?<=[.!?])\s+|\n+", d["opening"].strip()):
        fine = line and not ABOUT_US.search(line) and not checker.topic(line) and set(re.findall(r"\d+", line)) <= set(re.findall(r"\d+", known))
        (keep if fine else removed).append(line)
    if not keep:
        raise ValueError("the opening said nothing we can send")
    name = customers.find(who)["name"]
    claims = [card["we_can_say"][n - 1] for n in d["claims"]]
    text = "\n\n".join([f"Hello{' ' + name if name else ''},", " ".join(keep[:3]), " ".join([" ".join(card["what_we_sell"].split()), *(" ".join(c["say"].split()) for c in claims)]),
                        QUESTION, WAY_OUT, card["sign_emails_as"]])
    return result("waiting_for_owner", "a first letter waits for the owner", AskOwner(kind="first_letter", text=text, why="A first letter goes out only after your yes.",
                  data={"proof": [c["proof"] for c in claims], "product_version": card["version"], "removed": [r for r in removed if r]}))


def send(s):
    """The letter the owner said yes to. The item's number is in the letter's id, so it is sent once."""
    who, item = _who(s), inbox.get(s["task"]["payload"]["item"])
    if item["state"] != "closed" or item["answer"] != "send" or item["kind"] != "first_letter":
        raise enforcement.NotAllowed("the owner did not approve this letter")
    enforcement.check("outreach", "first_letter", who, approved=True)
    key = f"first-{item['id']}"
    if any(m.get("id") == key for m in chats.everything(who)):
        return result("done", "this letter was sent before")
    with db.tx():  # look again and send together: a message that arrives now waits until this is done, or stops the letter
        why = why_not_now(who, item)
        if why:
            return _not_sent(who, "first letter", why)
        if not db.count("first_letters", NUMBERS["first_letters_per_day"]):
            raise RuntimeError("today's number of first letters is reached")
        if not chats.add(who, {"id": key, "from": "sales", "kind": "offer", "text": item["text"]}):
            return result("nothing_to_do", "not sent: this person wants no offers or no messages")
        events.record("outreach sent", "outreach", who, letter=key, proof=item["data"].get("proof"), product_version=item["data"].get("product_version"))
    return result("done", "the first letter is sent", letter=key)


def remind(s):
    who, card = _who(s), _card()
    enforcement.check("outreach", "follow_up", who)
    text = f"Hello,\n\n{REMINDER}\n\n{WAY_OUT}\n\n{card['sign_emails_as']}"
    with db.tx():
        why = why_not_now(who, _item(s)) or ("" if _silent(who) else "they are not silent, or got enough reminders")
        if why:
            return _not_sent(who, "reminder", why)
        n = sum(str(m.get("id", "")).startswith("reminder-") for m in chats.everything(who)) + 1
        if not chats.add(who, {"id": f"reminder-{n}", "from": "sales", "kind": "offer", "text": text}):
            return result("nothing_to_do", "not sent: this person wants no offers or no messages")
        events.record("reminder sent", "outreach", who, letter=f"reminder-{n}")
    return result("done", "one reminder is sent", letter=f"reminder-{n}")


def route(s):
    return END if s.get("result") else {"outreach.first": "draft", "outreach.send": "send", "outreach.follow_up": "remind"}[s["task"]["kind"]]


def build():
    g = StateGraph(Work)
    for step in (look, draft, compose, send, remind):
        g.add_node(step.__name__, step)
    g.add_edge(START, "look")
    g.add_conditional_edges("look", route, ["draft", "send", "remind", END])
    g.add_edge("draft", "compose")
    for last in ("compose", "send", "remind"):
        g.add_edge(last, END)
    return g.compile()
