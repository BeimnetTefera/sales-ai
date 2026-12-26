"""Which kind of work goes to which agent, and where a run goes next. Plain code: no AI chooses a path."""
KINDS = {
    # again: may be put on the list while the same work is running (a new message, a new event). lead: the Lead may give this work.
    "conversation.reply": {"agent": "conversation", "priority": 9, "tries": 4, "again": True, "lead": True, "done_when": "every waiting message is answered, or the owner has to look"},
    "delivery.send": {"agent": "delivery", "priority": 8, "tries": 5, "done_when": "the factory has said yes or no to the order"},
    "delivery.check": {"agent": "delivery", "priority": 6, "tries": 3, "lead": True, "done_when": "we know the factory's newest state, and the customer knows it too"},
    "outreach.send": {"agent": "outreach", "priority": 6, "tries": 3, "done_when": "the letter the owner approved is sent once"},
    "lead.plan": {"agent": "lead", "priority": 5, "tries": 2, "again": True, "done_when": "every open point has a task, or waits for the owner"},
    "outreach.follow_up": {"agent": "outreach", "priority": 4, "tries": 3, "lead": True, "done_when": "one reminder is sent, or it is not allowed"},
    "outreach.first": {"agent": "outreach", "priority": 3, "tries": 3, "lead": True, "done_when": "a first letter waits for the owner's yes"},
    "research.company": {"agent": "research", "priority": 2, "tries": 3, "lead": True, "done_when": "the company is saved with proof, or marked as no fit"},
    "research.find": {"agent": "research", "priority": 2, "tries": 3, "lead": True, "done_when": "new companies are on the list to look at"},
}
AGENTS = ("lead", "research", "outreach", "conversation", "delivery")


def to_agent(state):
    """After "open": the agent of this task, or straight to the end if it may not run."""
    return "report" if state.get("result") else state["task"]["agent"]


def after_check(state):
    """After an agent is done: does the owner have to decide something?"""
    return "owner" if state["result"].get("ask_owner") else "report"
