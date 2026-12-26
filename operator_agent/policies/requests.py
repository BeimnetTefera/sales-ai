"""Questions waiting for the owner. The salesperson can only ask. Only the owner page can decide."""
import datetime
import json
import os
import threading
import time
from pathlib import Path

import yaml

from operator_agent.orchestration import events
from operator_agent.policies import approvals

FILE = Path(__file__).resolve().parents[2] / "var" / "requests.json"
DAYS_OPEN = 7  # an approval stops working after this many days
_lock = threading.Lock()


def _save(path, text):
    tmp = path.with_suffix(".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(text)
    os.replace(tmp, path)


def every():
    return json.loads(FILE.read_text()) if FILE.exists() else []


def last(customer):
    mine = [r for r in every() if r["customer"] == customer.strip().lower()]
    return mine[-1] if mine else None


def ask(customer, product, wants, message, newer=False):
    """One waiting question per customer. Asking again does not make a second one. newer: they changed what they ask for, so the waiting question shows the newest, and keeps the older ones."""
    with _lock:
        rows, who = every(), customer.strip().lower()
        have = next((r for r in rows if r["customer"] == who and r["state"] == "waiting"), None)
        if have and newer and have["message"] != message[:1000]:
            have.update(before=[*have.get("before", []), {"wants": have["wants"], "message": have["message"]}], wants=wants[:300], message=message[:1000])
            _save(FILE, json.dumps(rows, indent=1))
        if have:
            return False
        rows.append({"id": f"Q{len(rows) + 1}", "customer": who, "product": product, "wants": wants[:300],
                     "message": message[:1000], "asked": time.time(), "state": "waiting"})
        _save(FILE, json.dumps(rows, indent=1))
        events.record("owner asked", "conversation", who, about="price", request=rows[-1]["id"])
        return True


def withdraw(customer, why):
    """The customer took the price that they had. Nobody has to answer their question any more."""
    with _lock:
        rows = every()
        for r in rows:
            if r["customer"] == customer.strip().lower() and r["state"] == "waiting":
                r.update(state="withdrawn", decided=time.time(), why=why)
                _save(FILE, json.dumps(rows, indent=1))
                events.record("owner item closed", "code", r["customer"], about="price", request=r["id"], answer=why)


def decide(request_id, price=None, sure=False):
    """price = approve at that price; no price = refuse. sure: the owner confirmed a price far from the normal one."""
    from operator_agent.agents.conversation import salesperson  # here, because salesperson uses this file
    with _lock:
        rows = every()
        r = next((r for r in rows if r["id"] == request_id and r["state"] == "waiting"), None)
        if not r:
            raise ValueError("this question is already answered")
        if price is not None:
            if type(price) not in (int, float) or not 0 < price < 1_000_000:
                raise ValueError("type a price above 0")
            normal = yaml.safe_load(approvals.list_card(salesperson.CARD.read_text()))["price"]["amount"]
            if approvals.big_jump(normal, price) and not sure:
                raise ValueError(f"Are you sure? {price} USD is far from the normal price of {normal} USD.")
            old = approvals.open_for(r["customer"], r["product"])
            if old and any(x.get("approval") == old["id"] and x["customer"] == r["customer"] for x in rows):
                approvals.mark_used(old["id"])  # your answer to their earlier question. This one replaces it
            elif old:
                raise ValueError("this customer already has an open approval in approvals.yaml: close that one first")
            text = approvals.LIST.read_text()
            head = "".join(l for l in text.splitlines(True) if l.startswith("#"))
            data = yaml.safe_load(text)["approvals"] or []
            today = datetime.date.today()
            data.append({"id": f"A{len(data) + 1}", "customer": r["customer"], "product": r["product"], "price": price,
                         "approved_on": today, "ends_on": today + datetime.timedelta(days=DAYS_OPEN), "used": False})
            _save(approvals.LIST, head + yaml.safe_dump({"approvals": data}, sort_keys=False))
            r["approval"] = data[-1]["id"]
        r.update(state="refused" if price is None else "approved", decided=time.time())
        _save(FILE, json.dumps(rows, indent=1))
        events.record("owner decided", "owner", r["customer"], about="price", request=r["id"], price=price)


def note(customer, product):
    """What the AI is told about this customer's last question. Never the customer's own words."""
    r = last(customer)
    if not r:
        return "This customer has no question with the owner."
    if r["state"] == "waiting":
        return ("WAITING. You already asked the owner and there is no answer yet. If the customer asks, say you are still "
                "waiting. Do not ask the owner again.")
    if r["state"] == "refused":
        return ("ANSWERED: the owner said NO to a special price. The price on the card stays. This is the final answer: "
                "tell the customer the owner said no. Do not say you are waiting or checking, and do not ask again.")
    if approvals.open_for(customer, product):
        return ("ANSWERED: the owner said YES. The special price above is the answer to what the customer asked, and it "
                "already includes the discount. This is the final answer: tell the customer the owner approved it. "
                "Do not say you are waiting or checking, and do not ask again.")
    return "The owner's last approval for this customer is finished. There is no open question."
