"""The owner's goal and how far we are. Counted by code from our records, so no AI can say it is better than it is."""
import datetime
from pathlib import Path

import yaml

from operator_agent.agents.conversation import companies
from operator_agent.agents.delivery import orders

FILE = Path(__file__).resolve().parents[3] / "registry" / "owner" / "goal.yaml"
KEYS = {"id", "measure", "target", "starts", "days", "qualified_when", "why"}


def _qualified(g):
    return sum(any(companies.qualified(p, g["qualified_when"]) for p in c["people"][:1]) for c in companies._all().values())


MEASURES = {"qualified_customers": _qualified,
            "orders_approved": lambda g: sum(o["state"] in ("sending", "placed") for o in orders.every()),
            "apps_live": lambda g: sum(o["factory_state"] == "live" for o in orders.every())}


def load():
    g = yaml.safe_load(FILE.read_text())
    if set(g) != KEYS or g["measure"] not in MEASURES or type(g["target"]) is not int or g["target"] < 1 or type(g["days"]) is not int or g["days"] < 1:
        raise ValueError(f"goal.yaml is not filled in correctly. It needs {sorted(KEYS)}, a measure from {sorted(MEASURES)}, and whole numbers above 0")
    return g


def progress(today=None):
    g, today = load(), today or datetime.date.today()
    done, gone = MEASURES[g["measure"]](g), min(max((today - g["starts"]).days, 0), g["days"])
    should = g["target"] * gone / g["days"]
    return {"goal": g["id"], "measure": g["measure"], "target": g["target"], "done": done, "days_left": g["days"] - gone,
            "state": "reached" if done >= g["target"] else "missed" if gone >= g["days"] else "at risk" if done + 1 <= should else "on the way"}


def sentence(p):
    return f"Goal: {p['target']} {p['measure'].replace('_', ' ')}. Now: {p['done']}. Days left: {p['days_left']}. State: {p['state']}."
