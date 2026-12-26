"""The operator agent: one Lead and four specialists. Start: .venv/bin/python -m operator_agent.page"""
import importlib

# Where the parts live now. The short names still work (experiments and evaluation code use them) and give the same module.
MOVED = {
    "approvals": "policies.approvals",
    "cards": "agents.cards",
    "chats": "persistence.chats",
    "checker": "agents.conversation.checker",
    "companies": "agents.conversation.companies",
    "intent": "agents.conversation.intent.meaning",
    "model": "agents.model",
    "orders": "agents.delivery.orders",
    "package": "agents.conversation.package",
    "pick": "orchestration.doors",
    "practice_factory": "factory.practice",
    "reading": "agents.conversation.reading",
    "requests": "policies.requests",
    "reviewer": "agents.conversation.reviewer",
    "salesperson": "agents.conversation.salesperson",
}


def __getattr__(name):
    if name in MOVED:
        return importlib.import_module(f"{__name__}.{MOVED[name]}")
    raise AttributeError(name)
