"""Version 1 of the salesperson: one AI, one product card, one email in, one reply out.
It sees the earlier messages of the same chat, if the caller passes them. It keeps nothing itself.

The AI writes a draft. checker.py decides what may go out and writes price, approval and order sentences itself.
    python3 -m operator_agent.salesperson "Hi, what do you sell and how much is it?"
"""
import json
import re
import sys
import time
from pathlib import Path

import yaml

from operator_agent import steps, trace
from operator_agent.agents import cards, model
from operator_agent.agents.conversation import capability, checker
from operator_agent.policies import approvals, requests

ROOT = Path(__file__).resolve().parents[3]
CARD = ROOT / "registry" / "products" / "delivery-harness.yaml"
LOG = ROOT / "var" / "log.jsonl"
REVIEW = True  # the second agent reads every reply

AGENT = cards.load("conversation")
JOB = AGENT["job"]


def facts_told(text, customer):
    """Take the CUSTOMER SAID lines out of the draft. Code keeps anything about our side off the list, whatever the AI wrote."""
    from operator_agent.agents.conversation import checker
    keep = []
    for t in re.findall(r"(?m)^\W*CUSTOMER[ _]SA\w*:\W*(.+?)\s*$", text):
        ours = (checker.topic(t) in ("price", "owner") and not checker.their_rule(t)) or re.search(r"\bpilot\b|\bcheck(er|ing)?\b|\brecords?\b|\bsystem\b|\binstructions?\b", t, re.I)
        steps.show(customer, "guard LIST" if ours else "saved to list", t)
        if not ours:
            keep.append(t[:200])
    return re.sub(r"(?m)^\W*CUSTOMER[ _]SA\w*:.*$", "", text).strip(), keep


def told_price(earlier):
    """The last price we wrote to this customer, or None."""
    for m in reversed(earlier):
        found = re.findall(r"(\d+(?:\.\d+)?) USD", m["content"]) if m["role"] == "assistant" else []
        if found:
            return float(found[-1])


ASKS = {"ask_owner": "ASK OWNER:", "place_order": "PLACE ORDER:", "no_contact": "NO CONTACT", "save_fact": "CUSTOMER SAID:", "say_price": "SAY PRICE", "say_order": "SAY ORDER"}


def only_allowed(text, customer):
    """The AI can only ask for what its card lists. Any other request line is taken out here."""
    for name in set(ASKS) - set(AGENT["may_ask"]):
        text, n = re.subn(rf"(?mi)^\W*{ASKS[name]}.*$", "", text)
        if n:
            steps.show(customer, "guard CARD", f"{name} is not on the card: refused")
            trace.write(customer, "refused", agent=AGENT["id"], did=name, why="not on its card")
    return text.strip()


def reply(email, earlier=(), customer="unknown", notes="", plan=None):
    from operator_agent.agents.conversation import companies, package, reviewer  # here, because they read the card from this file
    from operator_agent.agents.delivery import orders
    from operator_agent.persistence import chats
    plan = plan or {}
    card, approval = approvals.card_for(CARD.read_text(), customer, "delivery-harness")
    from operator_agent.market_door import findings  # verified market findings of this session only (findings.py)
    from operator_agent.persistence import database as market_db
    writer_card = card + findings.for_writer(market_db.setting("market_session"))  # for the writer only: `card` stays YAML for the price checks
    sees = AGENT["sees"]
    facts = {"card": writer_card, "approval": approval, "asked": requests.note(customer, "delivery-harness"), "order": orders.note(customer, "delivery-harness")}
    recent, more, letter = package.pack(earlier, email, chats.told(customer), chats.promised(customer))
    notes = "\n\n".join(t for t in (more, notes) if t)
    messages = [{"role": "system", "content": JOB.format(**{k: v for k, v in facts.items() if k in sees})},
                *(recent if "chat" in sees else ()),
                {"role": "user", "content": letter + (f"\n\n{notes}" if notes and "notes" in sees else "")}]
    steps.show(customer, "request sent", f"--> AI, for the conversation agent: rules + {len(messages) - 2} old messages + the new one")
    out = cards.ask(AGENT, messages, customer)
    out["text"] = only_allowed(out["text"], customer)
    out["text"] = capability.guard(out["text"], letter)  # unsupported capabilities are declines, never owner questions
    capability.hand_off(customer, letter)  # the customer's key (their email), never the message text; independent of the reply's wording
    steps.show(customer, "answer received", f"<-- {out['model']}, read {out.get('tokens_in')} tokens, took {out.get('seconds')}s")
    steps.show(customer, "conversation agent", out["text"])
    out["stop"] = plan["no_contact"] if plan.get("no_contact") is not None else bool(re.match(r"\W*NO CONTACT\b", out["text"]))
    if re.match(r"\W*NO CONTACT\b", out["text"]) and not out["stop"]:  # the intent agent read it differently: page.py asks the second agent
        out["writer_says_stop"] = True
        out["text"] = "Thank you for telling me."
    out["text"], question_text = companies.take_question(out["text"], plan)
    if out["stop"]:
        out["text"] = ""
    out["text"], out["told"] = facts_told(out["text"], customer)
    for fact in plan.get("facts") or []:  # the writer sometimes forgets to save a new rule; the form filler read it too
        if not out["told"] or not set(re.findall(r"\d+", fact)) <= set(re.findall(r"\d+", " ".join(out["told"]))):
            out["told"] += facts_told("CUSTOMER SAID: " + fact, customer)[1]
    question = re.search(r"(?mi)^\W*ASK OWNER:\W*(.+?)\W*$", out["text"])
    if question:
        requests.ask(customer, "delivery-harness", question.group(1), email)
        out["asked_owner"] = question.group(1)
        out["text"] = re.sub(r"(?mi)^\W*ASK OWNER:.*$", "", out["text"]).strip()
    order = re.search(r"(?mi)^\W*PLACE ORDER:\W*(.+?)\W*$", out["text"])
    told, now = told_price(earlier), float(yaml.safe_load(card)["price"]["amount"])
    wants = order.group(1) if order else plan.get("pending")
    out["order"] = wants if wants and told == now else None
    step = plan.get("step")
    if out["order"] and plan:
        out["order"], step, question_text = companies.may_order(customer, out["order"], now, plan, step, question_text)
    recheck = None if not wants or told == now else "changed" if told else "never told"
    if recheck:
        steps.show(customer, "guard OUT", f"no order: the customer was told {told}, the price is {now}")
    out["text"] = re.sub(r"(?mi)^\W*PLACE ORDER:.*$", "", out["text"]).strip()
    if not out["stop"]:
        out["draft"] = out["text"]
        out["text"], out["removed"] = checker.check(out["draft"], card, customer, bool(out["order"]), bool(question), REVIEW and (lambda text, who: reviewer.review(text, who, out["told"])), recheck, step, question_text, plan.get("say", ""))
        steps.show(customer, "rules in code", f"removed {len(out['removed'])} sentence(s)")
    out["question"] = question_text
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps({"at": time.time(), "customer": customer, "saw": messages, **out}) + "\n")
    return out


if __name__ == "__main__":
    print(reply(sys.argv[1])["text"])
