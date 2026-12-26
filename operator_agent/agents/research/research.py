"""The Research agent. It finds companies and reads what they say about themselves. It writes to nobody: its card has no action that reaches a customer.

research.find:     take new names from the directory (code).
research.company:  read one page (AI), keep only what the page proves (code), save the prospect.
The directory is market/directory.yaml: made-up companies, for practice only.
"""
import re
from pathlib import Path

import yaml
from langgraph.graph import END, START, StateGraph

from operator_agent import trace
from operator_agent.agents import cards
from operator_agent.agents.conversation.intent.meaning import shows
from operator_agent.agents.conversation.reading import parse, plain
from operator_agent.graph.state import Work, result
from operator_agent.orchestration import events
from operator_agent.persistence import customers, database as db, memory
from operator_agent.policies import enforcement

DIRECTORY = Path(__file__).resolve().parents[3] / "market" / "directory.yaml"
CARD = cards.load("research")
AT_ONCE = 3


def _directory():
    return yaml.safe_load(DIRECTORY.read_text())["companies"] if DIRECTORY.exists() else []


def _known(domain):
    return bool(memory.recall("company", domain, "research") or db.row("SELECT 1 AS x FROM customers WHERE company=?", domain))


def more_to_find():
    return [c for c in _directory() if not _known(c["domain"]) and c["domain"] not in {f["domain"] for f in _list()}]


def _list():
    return db.setting("found") or []


def not_looked_at():
    return [f for f in _list() if not _known(f["domain"])]


def start(s):
    enforcement.check("research", "read_company")
    return {}


def find(s):
    with db.tx():
        new = [{"company": c["company"], "domain": c["domain"]} for c in more_to_find()[:AT_ONCE]]
        db.setting("found", _list() + new)
        if new:
            events.record("research done", "research", found=[n["domain"] for n in new])
    return result("done" if new else "nothing_to_do", f"{len(new)} new companies on the list", found=new)


def read_page(s):
    domain = s["task"]["payload"]["domain"]
    page = next((c for c in _directory() if c["domain"] == domain), None)
    if not page:
        return result("nothing_to_do", f"{domain} is not in the directory")
    if _known(domain):
        return result("nothing_to_do", f"we know {domain} already")
    from operator_agent.agents.conversation import salesperson
    card = yaml.safe_load(salesperson.CARD.read_text())
    text = CARD["job"].format(page=page["page"], offer=f"{card['what_we_sell']} For: {card['who_it_is_for']}")
    said = parse(cards.ask(CARD, [{"role": "user", "content": text}], f"company:{domain}")["text"])
    return {"desk": {"page": page, "said": said}}


NUMBER_WORDS = re.compile(r"\b(hundreds?|thousands?|millions?|billions?|dozens?)\b", re.I)


def _supported(fact, page):
    """The page has these words, and every number in the fact is in the words that should prove it."""
    if not (isinstance(fact, dict) and fact.get("fact") and shows(fact.get("quote"), page)):
        return False
    numbers = lambda t: {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", str(t))} | {w.lower().rstrip("s") for w in NUMBER_WORDS.findall(str(t))}
    return numbers(fact["fact"]) <= numbers(fact["quote"])


def prove(s):
    """Nothing is kept without the page's own words."""
    page, said = s["desk"]["page"], s["desk"]["said"]
    facts = [{"fact": str(f["fact"])[:200], "quote": f["quote"]} for f in said.get("facts") or [] if _supported(f, page["page"])]
    p = said.get("problem") if isinstance(said.get("problem"), dict) else {}
    problem = {"fact": str(p["fact"])[:200], "quote": p["quote"]} if _supported(p, page["page"]) else None
    email = customers.clean(said.get("email") or "")
    if not (re.fullmatch(r"[^@\s]+@[^@\s]+", email) and email in plain(page["page"]) and email.endswith("@" + page["domain"])):
        email = None
    refused = len(said.get("facts") or []) - len(facts)
    if refused:
        trace.write(f"company:{page['domain']}", "facts refused", agent="research", why="the page does not say this", did=said.get("facts"))
    return {"desk": {**s["desk"], "facts": facts, "problem": problem, "email": email, "fit": said.get("fit") is True and bool(problem) and bool(email)}}


def save(s):
    enforcement.check("research", "save_prospect")
    d, domain = s["desk"], s["desk"]["page"]["domain"]
    source = f"market/directory.yaml#{domain}"
    with db.tx():
        memory.remember("company", domain, "research", "fits" if d["fit"] else "does not fit, or no proof", source, replace=True)
        for f in d["facts"]:
            memory.remember("company", domain, "fact", f"{f['fact']} | \"{f['quote']}\"", source)
        if d["fit"]:
            memory.remember("company", domain, "problem", f"{d['problem']['fact']} | \"{d['problem']['quote']}\"", source, replace=True)
            name = str(d["said"].get("name") or "")
            customers.ensure(d["email"], name if name and plain(name) in plain(d["page"]["page"]) else None, source="research")
        events.record("research done", "research", d["email"] if d["fit"] else None, company=domain, fit=d["fit"], facts=len(d["facts"]))
    return result("done", f"{domain}: {'a possible customer' if d['fit'] else 'no fit'}, {len(d['facts'])} proven facts", company=d["page"]["company"], domain=domain, fit=d["fit"],
                  contact=d["email"], problem=d["problem"], facts=d["facts"], source=source)


def build():
    g = StateGraph(Work)
    for step in (start, find, read_page, prove, save):
        g.add_node(step.__name__, step)
    g.add_edge(START, "start")
    g.add_conditional_edges("start", lambda s: "find" if s["task"]["kind"] == "research.find" else "read_page", ["find", "read_page"])
    g.add_edge("find", END)
    g.add_conditional_edges("read_page", lambda s: END if s.get("result") else "prove", ["prove", END])
    g.add_edge("prove", "save")
    g.add_edge("save", END)
    return g.compile()
