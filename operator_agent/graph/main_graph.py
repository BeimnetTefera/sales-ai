"""The parent graph. One run = one task.

open -> the agent of this task -> check -> (owner) -> report
The Lead decides which tasks exist. It is one of the agents here, and it only runs when something important happened.
The task list (orchestration/) sits between two runs: that is how the Lead's plan becomes work for the others, and how their results reach the Lead.
"""
import functools

from langgraph.graph import END, START, StateGraph

from operator_agent.agents.delivery import orders
from operator_agent.graph import routing
from operator_agent.graph.state import Result, Work
from operator_agent.orchestration import events
from operator_agent.persistence import chats, customers, memory
from operator_agent.policies import enforcement, inbox


def open_(state):
    """A clean desk for every task, and the stop switch."""
    enforcement.running()
    if state["task"]["kind"] not in routing.KINDS:
        raise ValueError(f"nobody can do {state['task']['kind']}")
    return {"desk": {}, "result": {}}


def _sent(who, text=None, key=None):
    return any(m["from"] == "sales" and (m.get("id") == key if key else m["text"] == text) for m in chats.everything(who))


# "done" must be visible in our records. The agent's own word is not enough.
PROOF = {
    "conversation.reply": lambda t, who, d: not d.get("reply") or _sent(who, text=d["reply"]),
    "outreach.send": lambda t, who, d: _sent(who, key=f"first-{t['payload']['item']}"),
    "outreach.follow_up": lambda t, who, d: _sent(who, key=d.get("letter")),
    "research.company": lambda t, who, d: bool(memory.recall("company", t["payload"]["domain"], "research")),
    "delivery.send": lambda t, who, d: orders.get(t["payload"]["order"])["state"] != "sending",
}


def check(state):
    """An agent is done only with a result in the right shape, and with proof in our records. If not, the task fails and is tried again."""
    done, t = Result.model_validate(state.get("result")).model_dump(), state["task"]
    who = (customers.by_id(t["customer_id"]) or {}).get("email")
    if done["status"] == "done" and t["kind"] in PROOF and not PROOF[t["kind"]](t, who, done["data"]):
        raise RuntimeError(f"{t['agent']} said done, but our records do not show it")
    return {"result": done}


def owner(state):
    """The agent asks for a decision that only the owner may take."""
    ask, t = state["result"]["ask_owner"], state["task"]
    who = (customers.by_id(t["customer_id"]) or {}).get("email")
    inbox.add(ask["kind"], ask["text"], ask["why"], who, ask["ref"], ask["holds"], **ask["data"])
    return {}


def report(state):
    t, r = state["task"], state["result"]
    events.record("task done", t["agent"], t["customer_id"], t["id"], kind=t["kind"], status=r["status"], summary=r["summary"])
    return {}


def _agents():
    from operator_agent.agents.conversation import workflow as conversation
    from operator_agent.agents.delivery import delivery
    from operator_agent.agents.lead import lead
    from operator_agent.agents.outreach import outreach
    from operator_agent.agents.research import research
    return {"lead": lead, "research": research, "outreach": outreach, "conversation": conversation, "delivery": delivery}


def draw():
    """The graph without a place to save, for the picture and for tests."""
    g = StateGraph(Work)
    g.add_node("open", open_)
    for name, agent in _agents().items():
        g.add_node(name, agent.build())
        g.add_edge(name, "check")
    g.add_node("check", check)
    g.add_node("owner", owner)
    g.add_node("report", report)
    g.add_edge(START, "open")
    g.add_conditional_edges("open", routing.to_agent, [*routing.AGENTS, "report"])
    g.add_conditional_edges("check", routing.after_check, ["owner", "report"])
    g.add_edge("owner", "report")
    g.add_edge("report", END)
    return g


@functools.lru_cache(maxsize=4)
def _compiled(saver):
    return draw().compile(checkpointer=saver)


def graph():
    from operator_agent.persistence import checkpointer
    return _compiled(checkpointer.saver())
