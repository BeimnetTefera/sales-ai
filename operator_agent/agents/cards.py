"""Agent cards: registry/agents/<id>.yaml. Checked when the app starts, so a broken card stops the start, not a customer's reply."""
import functools
import string
from pathlib import Path

import yaml

from operator_agent import trace
from operator_agent.agents import model
from operator_agent.persistence import database as db

FOLDER = Path(__file__).resolve().parents[2] / "registry" / "agents"
MORE = {"thinking", "may_do", "calls_per_day"}  # may_do: actions, checked by policies/enforcement.py. calls_per_day: a limit for agents that start work themselves
KEYS = {"id", "version", "models", "max_tokens", "sees", "may_ask", "never", "job"}
SEES = {"card", "approval", "asked", "order", "chat", "letter", "notes", "lists", "next", "last", "today", "form", "boxes", "state", "kinds",
        "goal", "options", "happened", "page", "offer", "facts", "claims", "note", "customers", "most", "tries", "work", "limits", "for_owner"}
ACTIONS = {"ask_owner", "place_order", "no_contact", "save_fact", "say_price", "say_order"}


def check(card, name):
    known = {m[0] for m in model.MODELS + model.MORE}
    slots = {f for _, f, _, _ in string.Formatter().parse(str(card.get("job"))) if f is not None}
    for bad, why in (((set(card) - MORE) ^ KEYS, "missing or unknown lines"), ({card.get("id")} - {name}, "the id is not the file name"),
                     (set(card.get("models") or ["(none)"]) - known, "unknown model"), (set(card.get("sees") or []) - SEES, "unknown thing to see"),
                     (set(card.get("may_ask") or []) - ACTIONS, "unknown action"), (slots - set(card.get("sees") or []), "the job uses something the card may not see")):
        if bad:
            raise ValueError(f"agent card {name}: {why}: {sorted(map(str, bad))}")
    return card


@functools.cache
def load(name):
    return check(yaml.safe_load((FOLDER / f"{name}.yaml").read_text()), name)


def ask(card, messages, customer):
    """Ask this agent's model, or its backup with the same package. Every call is traced, failed ones too."""
    if "calls_per_day" in card and not db.count(f"calls:{card['id']}", card["calls_per_day"]):
        raise RuntimeError(f"{card['id']} has used its {card['calls_per_day']} AI calls for today")
    who = {"agent": card["id"], "card_version": card["version"], "saw": messages}
    try:
        out = model.ask(messages, use=card["models"], max_tokens=card["max_tokens"], **({"thinking": card["thinking"]} if "thinking" in card else {}))
    except Exception as err:
        trace.write(customer, "ai call", **who, error=str(err)[:500])
        raise
    trace.write(customer, "ai call", **who, model=out["model"], tokens_in=out.get("tokens_in"), tokens_out=out.get("tokens_out"),
                seconds=out.get("seconds"), first_tries_failed=out.get("errors") or None, answered=out["text"])
    return out
