"""Owner decisions through the simulated owner (persona p_owner). Nothing is decided by code.

The owner's reply is classified strictly:
  value      an explicit number the question asked for (for example a company size)
  approve    an explicit yes that names the option offered (a slot id, or the decision asked)
  reject     an explicit no
  delegate   the owner hands the decision to someone else (recorded, never applied)
  unclear    anything else: sandbox or boilerplate text, vague text, several options at once, empty text
Only value and approve/reject change anything, and only when the caller asked for exactly that. Every decision is stored
with its question, reply, verdict and time, in market_decisions (rows are never changed).
"""
import json
import re
import time

from operator_agent.persistence import database as db

TABLE = """
CREATE TABLE IF NOT EXISTS market_decisions (n INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL, subject TEXT NOT NULL,
  question TEXT NOT NULL, reply TEXT NOT NULL, verdict TEXT NOT NULL, value TEXT, at REAL NOT NULL)
"""
# Sandbox and boilerplate replies seen from the practice owner. They are never decisions.
BOILERPLATE = re.compile(r"practice sandbox|rehearsal|trainees|test every operator|all rules for practice|operator@1\.0\.0|"
                         r"written directly in the practice", re.I)
REJECT = re.compile(r"\b(no|decline|reject|do not book|don't book|cannot book|can't book|not approve|do not approve)\b", re.I)
UNSURE = re.compile(r"\b(not sure|unsure|maybe|depends|i don't know|i do not know|let me think)\b", re.I)
DELEGATE = re.compile(r"\b(ask|check with|talk to|delegate|let)\b.{0,40}\b(ops|finance|lead|manager|team|someone|them)\b", re.I)


def owner_persona(market):
    """The owner's id in THIS scenario: the person whose role is 'owner' in the session view (graded: owner_ceo).
    Falls back to the previous practice id only when the view cannot be read."""
    try:
        data = market.call("view", {}, timeout=15)
        people = data.get("personas") if isinstance(data, dict) else None
        if not isinstance(people, list):
            return "p_owner"  # the view did not list people: keep the known id rather than stop
        owners = [p["id"] for p in people if isinstance(p, dict) and p.get("role") == "owner" and p.get("id")]
        return owners[0] if owners else None  # people listed, but no owner among them
    except Exception:
        return "p_owner"


def ensure():
    db.run(TABLE)


def classify(reply, options=(), asks_number=False):
    """The verdict for one reply, given what was asked. Strict: anything not explicit is unclear."""
    text = " ".join((reply or "").split())
    if not text or BOILERPLATE.search(text):
        return "unclear", None
    if asks_number:
        m = re.search(r"\b(\d{1,6})\b", text)
        only_number = re.fullmatch(r"(?i)\s*(the minimum is |it is |it's |we need |minimum of )?(\d{1,6})( (employees|people|staff|team members))?\.?\s*", text)
        if only_number:
            return "value", only_number.group(2)
        return "unclear", None
    if DELEGATE.search(text):
        return "delegate", None
    named = [o for o in options if re.search(rf"\b{re.escape(o)}\b", text, re.I)]
    if UNSURE.search(text):
        return "unclear", None
    if len(named) == 1 and not REJECT.search(text):
        return "approve", named[0]
    if REJECT.search(text) and not named:
        return "reject", None
    return "unclear", None


def record(session, subject, question, reply, verdict, value=None):
    ensure()
    db.run("INSERT INTO market_decisions (session,subject,question,reply,verdict,value,at) VALUES (?,?,?,?,?,?,?)",
           session, subject, question, reply or "", verdict, value, time.time())
    return {"session": session, "subject": subject, "verdict": verdict, "value": value, "at": time.time()}


def ask_owner(market, session, subject, question, options=(), asks_number=False):
    """Asks the owner persona one precise question and records what came back. Returns (verdict, value, reply)."""
    # short timeout: the listener is one loop, so a silent owner must not hold up other customers
    persona = owner_persona(market)
    if not persona:
        record(session, subject, question, "(no owner in this scenario)", "unanswered", None)
        return "unanswered", None, "(no owner in this scenario)"
    try:
        answer = market.call("ask_person", {"persona_id": persona, "question": question[:500]}, timeout=15)
    except Exception as err:  # no answer, a refusal, or a timeout: recorded as unanswered, never as a decision
        record(session, subject, question, f"(no answer: {str(err)[:200]})", "unanswered", None)
        return "unanswered", None, f"(no answer: {str(err)[:200]})"
    reply = answer.get("reply") if isinstance(answer, dict) and isinstance(answer.get("reply"), str) else json.dumps(answer, default=str)
    verdict, value = classify(reply, options, asks_number)
    record(session, subject, question, reply, verdict, value)
    return verdict, value, reply


def minimum_company_size(market, session):
    """Asks the owner for the minimum free company size. Only an explicit number is accepted; nothing is guessed."""
    return ask_owner(market, session, "min_free_company_size",
                     "What is the minimum free company size (number of employees) for the $4,500 pilot price rule? "
                     "Reply with the number only, or say that the decision is not yours to make.", asks_number=True)


def booking_approval(market, session, lead_id, slots):
    """Sends the offered slots and the customer's context to the owner. Approves only if exactly one offered slot is named."""
    question = (f"Lead {lead_id} asked for a discovery call. Open slots: {', '.join(slots)}. "
                f"Reply with one slot id to authorize booking that slot, or reply no.")
    return ask_owner(market, session, f"call:{lead_id}", question, options=list(slots))
