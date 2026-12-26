"""Every person we talk to: one stable id (C-0001), one conversation thread. The email finds them, the id never changes.

An email address is a person, not a company. Two people are one company only with evidence:
- the owner said so, or
- Research read the company's own page on that domain, and the page names an address there.
A mail provider (yahoo.co.uk) is never a company. For every other domain with several people we do not know: they stay apart, nobody sees anything
of the other, and the owner is asked. The list of providers only saves the owner some questions. Nothing depends on it being complete.
"""
import re
import time

from operator_agent.persistence import database as db

PUBLIC = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "me.com", "proton.me", "protonmail.com", "aol.com", "gmx.com", "web.de", "mail.com", "qq.com", "163.com"}
PROVIDER = re.compile(r"(yahoo|ymail|hotmail|outlook|live|msn|gmail|googlemail|icloud|gmx|yandex|zoho|aol|protonmail)\.(com|net|[a-z]{2}|(co|com)\.[a-z]{2})")


def clean(email):
    return str(email).strip().lower()


def domain_of(person):
    return clean(person).rpartition("@")[2]


def domain_status(domain):
    """'company' (we have evidence), 'shared' (strangers), or 'unknown'."""
    if domain in PUBLIC or PROVIDER.fullmatch(domain):
        return "shared"
    r = db.row("SELECT status FROM domains WHERE domain=?", domain)
    return r["status"] if r else "unknown"


def company_of(person):
    """The key of the company file: the domain if we have evidence that it is one company, else this one person."""
    who = clean(person)
    return domain_of(who) if "@" in who and domain_status(domain_of(who)) == "company" else who


def find(email):
    return db.row("SELECT * FROM customers WHERE email=?", clean(email))


def by_id(customer_id):
    return db.row("SELECT * FROM customers WHERE id=?", customer_id) if customer_id else None


def ensure(email, name=None, source="wrote to us"):
    """This customer, made now if we do not know them yet."""
    found = find(email)
    if found:
        return found
    with db.tx():
        found = find(email)
        if found:
            return found
        n = db.row("SELECT count(*) AS n FROM customers")["n"] + 1
        cid = f"C-{n:04d}"
        db.run("INSERT INTO customers VALUES (?,?,?,?,?,?,?)", cid, clean(email), name, company_of(email), f"customer:{cid}", source, time.time())
        db.run("INSERT INTO permissions (customer_id) VALUES (?)", cid)
        if source == "research":
            trust_research(email)
        ask_owner(domain_of(email))
        return find(email)


def every():
    return db.rows("SELECT * FROM customers ORDER BY id")


def colleagues(email):
    """Everyone we know at this company, this person too. Only with evidence."""
    return db.rows("SELECT * FROM customers WHERE company=? ORDER BY id", company_of(email))


def neighbours(email):
    """Other people at the same domain, while nobody has said if they belong together. Only for our own caution: never tell one about the other."""
    who, domain = clean(email), domain_of(email)
    if "@" not in who or domain_status(domain) != "unknown":
        return []
    return [c["email"] for c in every() if c["email"] != who and domain_of(c["email"]) == domain]


def trust_research(email):
    """Research only saves an address that stands on the company's own page, on the same domain (agents/research/research.py). That is evidence."""
    if domain_status(domain_of(email)) == "unknown":
        settle(domain_of(email), "company", "research", "the company's own page names an address on this domain")


def ask_owner(domain):
    """Two people, one domain, no evidence: only the owner can say if they are colleagues."""
    from operator_agent.policies import inbox
    people = [c["email"] for c in every() if domain_of(c["email"]) == domain]
    if len(people) > 1 and domain_status(domain) == "unknown":
        inbox.add("same_company", f"{', '.join(people)} all write from {domain}.", "Are they one company, or strangers who use the same mail service? Until you answer we keep them apart.", ref=domain)


def settle(domain, status, by, why):
    """company: join their files. shared: they stay apart for good."""
    from operator_agent.agents.conversation import companies
    from operator_agent.agents.delivery import orders
    from operator_agent.orchestration import events
    from operator_agent.policies import inbox
    if status == "company" and (domain in PUBLIC or PROVIDER.fullmatch(domain)):
        raise ValueError(f"{domain} is a mail service. Its users are not one company")
    with db.tx():
        db.run("INSERT INTO domains VALUES (?,?,?,?,?) ON CONFLICT(domain) DO UPDATE SET status=excluded.status, set_by=excluded.set_by, why=excluded.why, at=excluded.at", domain, status, by, why, time.time())
        if status == "company":
            people = [c["email"] for c in every() if domain_of(c["email"]) == domain]
            companies.merge(domain, people)
        recount()
        if status == "company" and people:  # their answers are one form now, so their order may say something old
            orders.renew(people[0], [])
        for i in inbox.open_items("same_company"):
            if i["ref"] == domain:
                inbox.close(i["id"], status, by="owner" if by == "owner" else "code")
        events.record("company confirmed" if status == "company" else "people kept apart", by, domain=domain, why=why)


def recount():
    """The same company key everywhere it is written down."""
    for c in every():
        key = company_of(c["email"])
        db.run("UPDATE customers SET company=? WHERE id=?", key, c["id"])
        db.run("UPDATE inbox SET company=? WHERE customer_id=? AND state='open'", key, c["id"])
        db.run("UPDATE tasks SET lane=? WHERE customer_id=? AND status='pending' AND lane LIKE 'company:%'", f"company:{key}", c["id"])
