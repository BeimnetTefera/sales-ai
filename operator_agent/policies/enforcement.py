"""The gate before every action of an agent. Plain code. No agent, and not the Lead, can go around it.

An agent may do only what its card lists (may_do), at the level the owner set (registry/owner/policy.yaml), and nothing while the stop switch is on.
"""
from pathlib import Path

import yaml

from operator_agent.agents import cards
from operator_agent.orchestration import events
from operator_agent.orchestration.task_queue import Stopped
from operator_agent.persistence import database as db
from operator_agent.policies import inbox, permissions

RULES = yaml.safe_load((Path(__file__).resolve().parents[2] / "registry" / "owner" / "policy.yaml").read_text())
NUMBERS = RULES["numbers"]
WRITES = {"write_reply", "first_letter", "follow_up", "tell_order_news"}  # these reach a customer


class NotAllowed(Exception):
    """A rule says no. Trying again does not help."""


for _name in ("lead", "research", "outreach", "conversation", "delivery"):
    for _a in cards.load(_name).get("may_do", []):
        if RULES["actions"].get(_a, "never") == "never":
            raise ValueError(f"agent card {_name}: '{_a}' is not an action the owner allows")


def switch(stop):
    """The stop switch. Work that is running stops at its next step, nothing goes out, every message is still saved."""
    with db.tx():
        db.setting("stopped", bool(stop))
        events.record("stopped everything" if stop else "started again", "owner")


def running():
    if db.setting("stopped"):
        raise Stopped("the owner stopped the system")


def check(agent, action, who=None, approved=False):
    """Raises if this may not happen now. approved: the owner's yes for exactly this action, given by the code that holds it."""
    running()
    why = None
    if action not in cards.load(agent).get("may_do", []):
        why = f"{action} is not on the card of {agent}"
    elif RULES["actions"][action] == "owner" and not approved:
        why = f"{action} waits for the owner"
    elif who and action in WRITES and permissions.closed(who):
        why = "this person wants no messages, or may want none"
    elif who and action in WRITES and inbox.unread(who):
        why = "a message from this person is not understood yet"
    if why:
        events.record("refused by a rule", "code", who, agent=agent, action=action, why=why)
        raise NotAllowed(why)
    return RULES["actions"][action]
