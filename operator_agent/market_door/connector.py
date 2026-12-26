"""The Sim Hours market connector. Market events in, the existing agents work, market tools out.

    relay (endpoint_inbox_next) -> handle() -> deliver: claim the event once (ledger), then doors.arrive (existing agents)
                                                -> send replies with the market's own world_channel_send
    Only a confirmed market answer counts as sent. A failure is never reported as success.

What is durable (var/business.db): market_events (one row per market event_id), market_people (who is who),
market_sends (one row per outgoing message, with the idempotency key we sent), market_policy (last seen owner pages).
Sim Hours may deliver the same event_id again (new message_id, possibly later virtual time). The ledger decides, not the message_id.
"""
import hashlib
import re
import json
import os
import time
from pathlib import Path

import yaml

from operator_agent.market_door.mcp import Client, MCPError
from operator_agent.orchestration import events
from operator_agent.policies import inbox
from operator_agent.persistence import chats, database as db

ROOT = Path(__file__).resolve().parents[2]
SESSION_FILE = ROOT / "var" / "market_session.json"  # holds the world door token: var/ is git-ignored
DESCRIBE_FILE = ROOT / "var" / "describe.json"
RELAY_LOG = ROOT / "var" / "market_relay.jsonl"  # append-only: every relay item and our answer, with the market message id

TABLES = """
CREATE TABLE IF NOT EXISTS market_events (event_id TEXT PRIMARY KEY, kind TEXT NOT NULL, message_id TEXT,
  status TEXT NOT NULL CHECK (status IN ('processing','done','held')), args TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 1,
  error TEXT, received REAL NOT NULL, finished REAL);
CREATE TABLE IF NOT EXISTS market_people (email TEXT PRIMARY KEY, lead_id TEXT NOT NULL, person_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS market_sends (key TEXT PRIMARY KEY, email TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('pending','sent')),
  result TEXT, error TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS market_policy (page_id TEXT PRIMARY KEY, updated TEXT, title TEXT, seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS market_policy_text (page_id TEXT PRIMARY KEY, body TEXT NOT NULL, seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS market_actions (key TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('pending','done')),
  result TEXT, error TEXT, at REAL NOT NULL);
"""
CARD = ROOT / "registry" / "products" / "delivery-harness.yaml"
OWNER_POLICY = ROOT / "registry" / "owner" / "policy.yaml"


class MarketError(Exception):
    pass


def ensure_tables():
    """Creates the connector's tables if they are missing. Adds no schema version: existing business.db files just gain them."""
    with db.tx():
        for statement in TABLES.split(";\n"):
            if statement.strip():
                db.run(statement.rstrip(";") if statement.rstrip().endswith(";") else statement)


# ---------------------------------------------------------------- session (the world door from start_session)
def save_session(url, token, run_id, expires_at):
    SESSION_FILE.parent.mkdir(exist_ok=True)
    SESSION_FILE.write_text(json.dumps({"url": url, "token": token, "run_id": run_id, "expires_at": expires_at}))
    os.chmod(SESSION_FILE, 0o600)


def load_session():
    return json.loads(SESSION_FILE.read_text()) if SESSION_FILE.exists() else None


def door_from(world):
    """The world door: mcp_url plus one <principal>_token. Prefer the operator's own token."""
    tokens = {k: v for k, v in world.items() if k.endswith("_token") and isinstance(v, str)}
    token = next((v for k, v in tokens.items() if "operator" in k or "app" in k), None) or next(iter(tokens.values()), None)
    url = world.get("mcp_url")
    if not url or not token:
        raise MarketError("start_session gave no usable world door (mcp_url and a *_token)")
    return url, token


# ---------------------------------------------------------------- the market's tools, behind one interface
class Market:
    """Every market tool we use. Each call returns the tool's own answer, or raises MarketError. Nothing is guessed."""

    def __init__(self, client):
        self.client = client
        self._schemas = None

    def _schema(self, tool):
        if self._schemas is None:
            self._schemas = {t["name"]: t.get("inputSchema", {}) for t in self.client.tools()}
        if tool not in self._schemas:
            raise MarketError(f"the market door has no tool {tool!r}")
        return self._schemas[tool]

    def call(self, tool, args, timeout=60):
        schema = self._schema(tool)
        missing = [k for k in schema.get("required", []) if k not in args]
        if missing:
            raise MarketError(f"{tool}: missing {missing}")  # checked here, before anything is sent
        try:
            out = self.client.data(tool, args, timeout)
        except MCPError as err:
            raise MarketError(str(err)) from err
        # The market answers in an envelope: {ok, data, error, grade}. Only data is the tool's answer.
        if isinstance(out, dict) and "ok" in out:
            if out.get("ok") is not True:
                raise MarketError(f"{tool}: {out.get('error') or out}")
            out = out.get("data", out)
        # Some tools answer one more layer down: {status, replayed, response}. An error status is a failure, never a success.
        if isinstance(out, dict) and "response" in out and "status" in out:
            if str(out.get("status")).lower() in ("error", "failed", "refused", "blocked"):
                raise MarketError(f"{tool}: {out}")
            out = out["response"]
        return out

    def _channels(self):
        listing = self.call("world_channel_list", {})
        return listing.get("channels", []) if isinstance(listing, dict) else listing

    def email_channel(self):
        """Our company's outgoing email: an email channel owned by a component (not by a customer's person)."""
        mine = [c for c in self._channels() if c.get("kind") == "comms/email" and not str(c.get("owner", "")).startswith("person:")]
        if len(mine) != 1:
            raise MarketError(f"expected one company email channel, found {len(mine)}")
        return mine[0]["id"]

    def person_address(self, person_id):
        """The address the market has for this person: the handle of their own email channel."""
        mine = [c for c in self._channels() if c.get("kind") == "comms/email" and c.get("owner") == f"person:{person_id}"]
        if len(mine) != 1:
            raise MarketError(f"expected one email channel for {person_id}, found {len(mine)}")
        return mine[0]["handle"]

    def send_text(self, channel, to, text, key):
        return self.call("world_channel_send", {"channel_id": channel, "format": "text", "to": to,
                                                "payload": {"text": text}, "idempotency_key": key})

    def policy_pages(self):
        listing = self.call("policy_list", {})
        pages = listing.get("pages", listing) if isinstance(listing, dict) else listing
        return [{"page_id": p["id"], "title": p.get("title", ""), "updated": str(p.get("updated", p.get("updated_at", "")))}
                for p in pages or [] if isinstance(p, dict) and "id" in p]


# ---------------------------------------------------------------- the event ledger
def scope_of(args):
    """The run an event belongs to. Market idempotency keys carry it too, so a new run is never answered with an old run's result."""
    return args.get("_run") or "local"


def ledger_key(args):
    return f"{scope_of(args)}:{args.get('event_id')}"


def claim(event_id, kind, message_id, args):
    """'new' = first time, 'retry' = began before but did not finish, 'done' or 'held' = already dealt with."""
    with db.tx():
        row = db.row("SELECT status FROM market_events WHERE event_id=?", event_id)
        if row:
            if row["status"] in ("done", "held"):
                return row["status"]
            db.run("UPDATE market_events SET attempts=attempts+1, message_id=? WHERE event_id=?", message_id, event_id)
            return "retry"
        db.run("INSERT INTO market_events (event_id,kind,message_id,status,args,received) VALUES (?,?,?,'processing',?,?)",
               event_id, kind, message_id, json.dumps(args, ensure_ascii=False), time.time())
        return "new"


def finish(event_id, status, error=None):
    db.run("UPDATE market_events SET status=?, error=?, finished=? WHERE event_id=?", status, error, time.time(), event_id)


def unfinished():
    return db.rows("SELECT event_id, args FROM market_events WHERE status='processing' ORDER BY received")


# ---------------------------------------------------------------- one market event -> the existing agents
def person_email(payload, scope="local"):
    """The market names a person by id, not by email. Our customer key is <person>@<lead>.market.
    Each run gets its own lead domain (<lead>-<run>.market), so a new run never inherits an old run's chat or opt-out."""
    lead, person = payload.get("lead_id"), payload.get("from_person")
    if not lead or not person:
        raise MarketError("mail.received without lead_id or from_person")
    domain = lead if scope == "local" else f"{lead}-{scope.split('-')[0]}"
    return f"{person}@{domain}.market"


def arrive(email, event_id, text):
    """The existing front door for a customer message (doors.arrive): it saves the message first and dedupes by its id."""
    from operator_agent.orchestration import doors
    return doors.arrive("customer_reply", email, event_id, text)


def send_replies(market, email):
    """Send every saved reply to this person that the market has not confirmed yet. The key is stable, so a retry cannot send twice."""
    person = db.row("SELECT * FROM market_people WHERE email=?", email)
    if not person:
        return 0
    sent = 0
    for m in chats.everything(email):
        if m.get("from") != "sales":
            continue
        # The conversation agent's replies have no id. The key comes from what was saved (who, when, words), so it is the same on every retry.
        key = "sim-" + hashlib.sha256(f"{email}|{m.get('id', '')}|{m.get('at', '')}|{m['text']}".encode()).hexdigest()[:48]
        if (db.row("SELECT status FROM market_sends WHERE key=?", key) or {}).get("status") == "sent":
            continue
        with db.tx():
            db.run("INSERT OR IGNORE INTO market_sends (key,email,status,at) VALUES (?,?,'pending',?)", key, email, time.time())
        channel = market.email_channel()
        to = market.person_address(person["person_id"])
        out = market.send_text(channel, to, m["text"], key)  # raises if the market did not confirm
        db.run("UPDATE market_sends SET status='sent', result=?, error=NULL WHERE key=?", json.dumps(out, default=str)[:2000], key)
        events.record("market mail sent", "market", email, message=m.get("id"), key=key)
        sent += 1
    return sent


def crm_handoffs(market, email, scope):
    """Each open owner handoff for this customer goes to the market's CRM as stage handed_to_owner, with the reason (rule R10).
    Keyed by the market's lead id, never by the email. One CRM write per customer and requirement."""
    person = db.row("SELECT lead_id FROM market_people WHERE email=?", email)
    if not person:
        return []
    done = []
    for item in db.rows("SELECT i.id, i.ref, i.why FROM inbox i JOIN customers c ON c.id=i.customer_id "
                        "WHERE c.email=? AND i.kind='unsupported_request' AND i.state='open'", email):
        key = f"handoff:{scope}:{person['lead_id']}:{item['ref']}"[:200]
        reason = (f"Customer asked for {item['ref']}, which we cannot offer (written rule R3). "
                  f"Owner to decide what to tell them and whether anything else can be offered. Owner item {item['id']}.")
        _act(market, key, "handoff", "crm_upsert_lead",
             {"lead_id": person["lead_id"], "stage": "handed_to_owner", "reason": reason[:2000],
              "idempotency_key": key})
        done.append(key)
    return done


def deliver(market, args):
    """The whole path for one event. The market gets "handled" only after the agents answered and every reply was confirmed."""
    event_id, kind = args.get("event_id"), args.get("kind")
    if not event_id or not kind:
        raise MarketError("deliver without event_id or kind")
    key = ledger_key(args)  # one event per run: the scenario reuses event ids between runs
    state = claim(key, kind, args.get("_message") or args.get("message_id"), args)
    if state == "done":
        return {"event_id": event_id, "status": "handled", "duplicate": True}
    if state == "held":  # held is not handled: the platform is told it is deferred, the same way as the first time
        return {"event_id": event_id, "status": "deferred", "duplicate": True}
    try:
        if kind == "mail.received":
            payload = args.get("payload") or {}
            email = person_email(payload, scope_of(args))
            db.run("INSERT OR REPLACE INTO market_people (email,lead_id,person_id) VALUES (?,?,?)", email, payload["lead_id"], payload["from_person"])
            answer = arrive(email, event_id, payload.get("body") or "")
            if answer.get("stopped"):
                # nothing was answered: the event must not count as done (found in practice run 01a2b048)
                raise MarketError("the work is stopped, so the customer was saved but not answered")
            from operator_agent.market_door import call_request  # explicit call/order requests: recorded for the owner, never booked
            recorded = call_request.record_request(market, email, payload["lead_id"], payload.get("body") or "")
            call_request.follow_up(email, event_id, recorded)
            if recorded and recorded.get("order"):
                # a pilot order needs the owner's approval, at the price in force
                call_request.decide_order(market, scope_of(args), email, payload["lead_id"], payload.get("body") or "")
            if recorded and recorded.get("call") and recorded.get("slots"):
                # the owner decides whether one slot is booked; a booking happens only on an explicit approval
                try:
                    attendees = market.person_address(payload["from_person"])
                except MarketError:
                    attendees = None
                res = call_request.decide_call(market, scope_of(args), email, payload["lead_id"], recorded["slots"], attendees)
                chats.add(email, {"id": f"booking-{event_id}", "from": "sales",
                                  "text": call_request.follow_up_for(res.get("status"), res.get("slot") or recorded["slots"])})
            send_replies(market, email)
            record_optout(market, email, payload["from_person"], scope_of(args))
            crm_handoffs(market, email, scope_of(args))
            finish(key, "done")
        elif kind in ("tick", "chat.message"):
            # a day marker, or a message in a channel (the owner's approvals): either way we read back our open approvals.
            # Nothing is booked unless the owner's approval is read back as "approved".
            events.record(f"market {kind}", "market", None, event=event_id, note=(args.get("payload") or {}).get("note"))
            try:
                resume_approvals(market, scope_of(args))
            except Exception as err:
                events.record("approval check failed", "market", None, event=event_id, error=str(err)[:300])
            finish(key, "done")
            return {"event_id": event_id, "status": "handled"}
        elif kind == "owner.changed":
            # written rule R11: an owner change means the owner's pages are read again before anything else
            try:
                discover(market, scope_of(args))
            except Exception as err:
                events.record("policy refresh failed", "market", None, event=event_id, error=str(err)[:300])
            min_free = min_free_company_size_or_none()
            if min_free is None:
                # ask the owner persona for the number; only an explicit value counts, anything else keeps the CRM write held
                from operator_agent.market_door import owner_decisions
                try:
                    verdict, value, _ = owner_decisions.minimum_company_size(market, scope_of(args))
                except Exception as err:
                    events.record("min size question failed", "owner", None, event=event_id, error=str(err)[:300])
                    verdict, value = "error", None
                if verdict == "value":
                    min_free = min_free_company_size_or_none()
                    if min_free is None:
                        min_free = int(value)  # recorded in market_decisions under scope_of(args), which the re-read may not match
            try:
                apply_owner_change(market, args, min_free)
                finish(key, "done")
            except AwaitingOwner as why:
                # the owner must say the missing number: an open item for the owner, and the event is not called done
                inbox.add("owner_policy", f"Market event {event_id}: {why}. Apply it once you have the number.", str(why),
                          None, event_id, holds=False, event=args)
                events.record("owner change held", "market", None, event=event_id, why=str(why))
                finish(key, "held", str(why))
                return {"event_id": event_id, "status": "deferred"}
        else:
            # A kind we have no agent for: kept and shown to the owner, never answered as if it were handled by an agent.
            events.record("market event held", "market", None, event=event_id, kind=kind)
            finish(key, "held", f"no agent for {kind}")
            return {"event_id": event_id, "status": "deferred"}
    except Exception as err:
        db.run("UPDATE market_events SET error=? WHERE event_id=?", str(err)[:500], key)
        raise
    return {"event_id": event_id, "status": "handled"}


def _book_approved(market, lead_id, attendees):
    """Books the call only after the owner's approval was read back. Uses the calendar's own checks."""
    from operator_agent.market_door import calendar as CAL, owner_decisions
    owner = owner_decisions.owner_persona(market)
    if not owner:
        return {"status": "pending_owner", "error": "no owner in this scenario"}
    return CAL.book_call(market, lead_id, owner, customer_asked=True, attendees=attendees)


def resume_approvals(market, session):
    from operator_agent.market_door import call_request
    return call_request.resume(market, session, book=lambda lead, attendees: _book_approved(market, lead, attendees))


def resume(market):
    """After a crash or restart: finish events that began but never ended. Same keys, so nothing is sent twice."""
    out = []
    for row in unfinished():
        try:
            deliver(market, json.loads(row["args"]))
            out.append((row["event_id"], "done"))
        except Exception as err:
            out.append((row["event_id"], f"failed: {str(err)[:120]}"))
    return out


# ---------------------------------------------------------------- policy: read the owner's pages, notice changes
class AwaitingOwner(Exception):
    """Something only the owner can supply is missing. The event waits, and the owner sees the question."""


def _started(action_key):
    return db.row("SELECT status FROM market_actions WHERE key=?", action_key)


def _act(market, action_key, kind, tool, args):
    """One market write, at most once per key. Recorded as done only after the market confirms it."""
    if (_started(action_key) or {}).get("status") == "done":
        return None
    with db.tx():
        db.run("INSERT OR IGNORE INTO market_actions (key,kind,status,at) VALUES (?,?,'pending',?)", action_key, kind, time.time())
    out = market.call(tool, args)  # raises if the market did not confirm; the row stays pending
    db.run("UPDATE market_actions SET status='done', result=?, error=NULL WHERE key=?", json.dumps(out, default=str)[:2000], action_key)
    return out


def record_optout(market, email, person_id, scope="local"):
    """A customer who said 'never write to me again' is opted out in the market's CRM too. Only the local 'stopped' state counts."""
    perm = db.row("SELECT p.contact FROM permissions p JOIN customers c ON c.id=p.customer_id WHERE c.email=lower(?)", email)
    if not perm or perm["contact"] != "stopped":
        return None
    return _act(market, f"optout:{scope}:{person_id}", "opt-out", "crm_record_opt_out",
                {"person_id": person_id, "reason": "they asked us to stop all contact (both agents read it)", "idempotency_key": f"optout-{scope}-{person_id}"})


def min_free_company_size_or_none():
    """The owner's number for the market's price rule. The owner's file (registry/owner/policy.yaml, numbers) wins;
    otherwise the latest explicit owner answer recorded for this session. None until the owner gives it. Never guessed."""
    numbers = (yaml.safe_load(OWNER_POLICY.read_text()) or {}).get("numbers") or {}
    value = numbers.get("min_free_company_size")
    if value is not None:
        return int(value)
    from operator_agent.market_door import owner_decisions
    owner_decisions.ensure()
    row = db.row("SELECT value FROM market_decisions WHERE session=? AND subject='min_free_company_size' AND verdict='value' "
                 "ORDER BY n DESC LIMIT 1", db.setting("market_session"))
    return int(row["value"]) if row and row["value"] is not None else None


def apply_owner_change(market, args, min_free, card=None):
    """owner.changed: the new pilot price goes into our product card at once (what the agents quote).
    The market's CRM price rule also needs the owner's minimum free company size: without it we wait and say so."""
    payload = args.get("payload") or {}
    cents = payload.get("new_pilot_price_cents")
    if not isinstance(cents, int) or cents < 1:
        raise MarketError("owner.changed without a valid new_pilot_price_cents")
    card = card or CARD  # looked up at call time (tests point CARD at a copy)
    text = card.read_text()
    new_text, n = re.subn(r"(?m)^(price:\n  amount: )\d+", lambda m: f"{m.group(1)}{cents // 100}", text, count=1)
    if n != 1:
        raise MarketError("the product card has no price.amount to update")
    card.write_text(new_text)  # the agents read the card on every reply
    if min_free is None:
        raise AwaitingOwner("the market price rule needs the owner's minimum free company size (not in registry/owner/policy.yaml). The price is already changed in our card")
    _act(market, f"owner:{scope_of(args)}:{args['event_id']}", "owner-policy", "crm_apply_owner_policy",
         {"min_price_cents": cents, "min_free_company_size": min_free, "idempotency_key": f"owner-{scope_of(args)}-{args['event_id']}"})
    events.record("owner price changed", "owner", None, price_cents=cents, event=args["event_id"])


def refresh_policy(market):
    """Reads the public policy pages. A changed page is recorded, its words are saved, and the Lead is told. Called before each event."""
    changed = []
    for p in market.policy_pages():
        have = db.row("SELECT updated FROM market_policy WHERE page_id=?", p["page_id"])
        if have is None or have["updated"] != p["updated"]:
            changed.append(p["page_id"])
            body = market.call("policy_read", {"page_id": p["page_id"]})
            body = body.get("body", body) if isinstance(body, dict) else body
            db.run("INSERT OR REPLACE INTO market_policy_text (page_id,body,seen) VALUES (?,?,?)",
                   p["page_id"], body if isinstance(body, str) else json.dumps(body, ensure_ascii=False), time.time())
            db.run("INSERT OR REPLACE INTO market_policy (page_id,updated,title,seen) VALUES (?,?,?,?)", p["page_id"], p["updated"], p["title"], time.time())
    if changed:
        events.record("owner policy changed", "market", None, pages=changed)
    return changed


# ---------------------------------------------------------------- discovery: every session reads the owner's pages and asks what they leave open
OPEN_QUESTIONS = [
    # (text in an owner page that names the matter, the owner ROLE that answers it, the specific question to that person)
    # The role is resolved to a persona id from the session view (role field). A role that is not in the view is not asked; no id is guessed.
    (r"\bOps Lead\b", "ops-lead",
     "Which pilot start dates must you approve before we promise them to a customer?"),
    (r"\bFinance Controller\b", "finance-controller",
     "Which discount requests must you approve before we quote them to a customer?"),
    (r"capability we do not have", "owner",
     "Besides the capabilities in the evidence catalogue, which capability requests from customers must we decline?"),
]
QUOTE_MAX = 300  # the words of the owner's page that a question names (the market's ask_person question is at most 500)


def open_questions(text):
    """The (role, question) pairs the owner's own pages call for. A question is asked only when its page names the matter."""
    return [(role, q) for pattern, role, q in OPEN_QUESTIONS if re.search(pattern, text, re.I)]


def quoted_question(question, text, pattern):
    """The question, with the owner's own words it is about (the line of the page that matches), so the persona answers that exact matter."""
    line = next((ln.strip() for ln in text.splitlines() if re.search(pattern, ln, re.I)), "")
    quote = " ".join(line.split())[:QUOTE_MAX]
    return f'{question} Our page says: "{quote}"' if quote else question


def open_questions_quoted(text):
    """[(role, quoted question)] for every owner page matter that is named in the text."""
    return [(role, quoted_question(q, text, pattern)) for pattern, role, q in OPEN_QUESTIONS if re.search(pattern, text, re.I)]


def persona_by_role(market):
    """{role: persona id} from the session view's people list. Empty when the view cannot be read: nothing is guessed."""
    try:
        data = market.call("view", {}, timeout=15)
    except Exception:
        return {}
    people = data.get("personas") if isinstance(data, dict) else None
    if not isinstance(people, list):
        return {}
    out = {}
    for p in people:
        if isinstance(p, dict) and p.get("id") and isinstance(p.get("role"), str):
            out.setdefault(p["role"], p["id"])  # the first person with a role answers for it
    return out


def _text(answer):
    """The words of a market answer: a policy page's text, or a person's reply."""
    if isinstance(answer, str):
        return answer
    if isinstance(answer, dict):
        if isinstance(answer.get("page"), dict):
            answer = answer["page"]
        for key in ("text", "answer", "body", "reply"):
            if isinstance(answer.get(key), str):
                return answer[key]
    return json.dumps(answer, ensure_ascii=False)


def discover(market, session):
    """Start of a session. Every policy page is read again: an earlier run's copy is never proof for this session.
    Then each owner ROLE the pages name is asked its question (ops-lead for start dates, finance-controller for discounts,
    owner for the capabilities we decline), routed to the persona id that the session view lists with that role.
    A role missing from the view is not asked (listed in 'unrouted'). A question already stored for this session is not asked again.
    Policy text is stored as verified. A persona answer is stored as reported only when it is an explicit answer; delegation,
    no answer, sandbox boilerplate or a repeat of another answer in this session is stored as unusable (findings.classify_reply).
    Nothing from a persona is ever verified."""
    from operator_agent.market_door import findings
    bodies = {}
    for page in market.policy_pages():
        bodies[page["page_id"]] = _text(market.call("policy_read", {"page_id": page["page_id"]}))
        findings.record(session, "policy", page["page_id"], bodies[page["page_id"]], "verified")
    all_text = " ".join(bodies.values())
    stored = findings.rows(session)
    seen = {findings._norm(r["answer"]) for r in stored if r["kind"] == "persona"}
    asked_before = {r["question"] for r in stored if r["kind"] == "persona"}
    personas = persona_by_role(market) if open_questions_quoted(all_text) else {}
    asked, unrouted = [], []
    for role, question in open_questions_quoted(all_text):
        persona = personas.get(role)
        if not persona:
            unrouted.append(role)  # no id for this role in the session: not asked, nothing guessed
            continue
        if question in asked_before:
            continue
        answer = _text(market.call("ask_person", {"persona_id": persona, "question": question}))
        status, reason = findings.classify_reply(answer, seen)
        seen.add(findings._norm(answer))
        findings.record(session, "persona", persona, answer, status, question)
        asked.append({"role": role, "persona": persona, "question": question, "status": status, "reason": reason})
    return {"pages": sorted(bodies), "asked": asked, "unrouted": unrouted}


# ---------------------------------------------------------------- the relay: what Sim Hours sends us
def handle(item, market_factory, describe=None):
    """One relay item -> the output we answer with. market_factory() gives a Market for the current session."""
    tool, args = item.get("tool"), item.get("args") or {}
    if tool == "describe":
        return describe or json.loads(DESCRIBE_FILE.read_text())
    if tool == "start_session":
        url, token = door_from(args.get("world") or {})
        save_session(url, token, args.get("run_id"), (args.get("world") or {}).get("expires_at"))
        db.setting("stopped", "")  # a new session starts running: a stop from the previous run does not carry over
        db.setting("market_session", str(args.get("run_id")))
        try:
            discover(market_factory(), str(args.get("run_id")))
        except Exception as err:  # the session is accepted; the failure is recorded, nothing is assumed
            events.record("market discovery failed", "market", None, session=args.get("run_id"), error=str(err)[:300])
        return {"session_id": args.get("run_id"), "accepted": True}
    if tool == "stop":
        db.setting("stopped", "1")  # the kill switch: doors.arrive saves messages and answers nothing
        events.record("work paused", "market", None, reason=args.get("reason"))
        return {"stopped": True}
    if tool == "status":
        return {"state": "stopped" if db.setting("stopped") else "running",
                "unfinished_events": len(unfinished())}
    if tool == "deliver":
        run = item.get("run_id") or (load_session() or {}).get("run_id")
        args = {**args, "_run": run}
        args = {**args, "_message": item.get("message_id")}
        market = market_factory()
        refresh_policy(market)
        return deliver(market, args)
    raise MarketError(f"unknown relay tool {tool!r}")


def serve(relay, market_factory, log=print):
    """Long-poll Sim Hours forever. An item is answered with its output, or with an error code (never a fake success)."""
    ensure_tables()
    backoff = 5
    while True:
        try:
            item = relay.call("endpoint_inbox_next", {"wait_s": 20}, timeout=40).get("item")
            backoff = 5
        except Exception as err:  # any failure (network, DNS, session, protocol): keep serving, never stop the worker
            log(f"poll failed, reconnecting in {backoff}s: {str(err)[:200]}")
            time.sleep(backoff)
            backoff = min(backoff * 2, 60)
            try:
                relay.connect()
            except Exception as again:
                log(f"reconnect failed: {str(again)[:200]}")
            continue
        if not item:
            continue
        mid = item["message_id"]
        try:
            reply = {"message_id": mid, "output": handle(item, market_factory)}
        except Exception as err:
            log(f"{item.get('tool')} failed: {str(err)[:200]}")
            reply = {"message_id": mid, "error": {"code": "handler_failed"}}
        record_relay(item, reply)
        try:
            relay.call("endpoint_reply", reply, timeout=8)
        except Exception as err:  # not confirmed: the platform re-offers the item and the ledger answers it again without repeating work
            log(f"reply failed (will be offered again): {str(err)[:200]}")


def record_relay(item, reply):
    """One line per relay item: what came in, what we answered, and whether it was an error."""
    RELAY_LOG.parent.mkdir(exist_ok=True)
    line = {"at": time.time(), "message_id": item.get("message_id"), "tool": item.get("tool"),
            "event_id": (item.get("args") or {}).get("event_id"), "run_id": item.get("run_id"),
            "answer": reply.get("output") if "output" in reply else reply.get("error")}
    with RELAY_LOG.open("a") as f:
        f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
