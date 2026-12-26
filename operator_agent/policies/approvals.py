"""Finds the owner's open approval for one customer. The code decides which one counts, not the AI."""
import datetime
import json
import os
import re
import threading
from pathlib import Path

import yaml

LIST = Path(__file__).resolve().parents[2] / "registry" / "owner" / "approvals.yaml"
PRICE = Path(__file__).resolve().parents[2] / "var" / "price.json"  # the last list price we accepted
FIELDS = {"id", "customer", "product", "price", "approved_on", "ends_on", "used"}


def big_jump(old, new):
    return not old / 2 <= new <= old * 2


def _accept(amount):
    PRICE.parent.mkdir(exist_ok=True)
    tmp = PRICE.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps({"price": amount}))
    os.replace(tmp, PRICE)


def doubtful_price(card):
    """The new list price, if it is less than half or more than double the old one and the owner has not confirmed it. Else None."""
    new = yaml.safe_load(card)["price"]["amount"]
    if not PRICE.exists():
        _accept(new)
    old = json.loads(PRICE.read_text())["price"]
    if big_jump(old, new):
        return {"old": old, "new": new}
    if new != old:
        _accept(new)
    return None


def confirm_price(card, amount):
    if yaml.safe_load(card)["price"]["amount"] != amount:
        raise ValueError("the price changed again, please look once more")
    _accept(amount)


def list_card(card):
    """The card with the list price we may use. A doubtful new price is not used until the owner says yes."""
    d = doubtful_price(card)
    return _with_price(card, d["old"]) if d else card


def _with_price(card, amount):
    card, n = re.subn(r"(?m)^  amount: .*$", f"  amount: {amount}", card)
    if n != 1:
        raise ValueError("could not set the price on the card")
    return card


def open_for(customer, product, today=None):
    today = today or datetime.date.today()
    found = []
    for a in yaml.safe_load(LIST.read_text())["approvals"] or []:
        if set(a) != FIELDS or type(a["used"]) is not bool:
            raise ValueError(f"approval {a.get('id')} is not filled in correctly, so nothing is approved")
        if (a["customer"].strip().lower() == customer.strip().lower() and a["product"] == product
                and not a["used"] and a["approved_on"] <= today <= a["ends_on"]):
            found.append(a)
    if len(found) > 1:
        raise ValueError(f"{customer} has {len(found)} open approvals: the owner must keep only one")
    return found[0] if found else None


def mark_used(approval_id):
    """The deal is done: it stops working, and the line stays so we can trace it."""
    text = LIST.read_text()
    data = yaml.safe_load(text)["approvals"] or []
    for a in data:
        if a["id"] == approval_id:
            a["used"] = True
    tmp = LIST.with_suffix(".tmp")
    tmp.write_text("".join(l for l in text.splitlines(True) if l.startswith("#")) + yaml.safe_dump({"approvals": data}, sort_keys=False))
    os.replace(tmp, LIST)


def card_for(card, customer, product):
    """The product card with ONE price: the approved one if there is one, else the normal one. Plus a line saying which."""
    card, a = list_card(card), open_for(customer, product)
    if not a:
        return card, "Nothing special is approved for this customer. The price on the card is their price."
    return _with_price(card, a["price"]), (f"The owner approved a special price for this customer: {a['price']} USD, until {a['ends_on']} "
                  f"(approval {a['id']}). The card already shows it. If they ask about it, confirm it.")
