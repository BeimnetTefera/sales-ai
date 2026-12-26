"""What we learned from the market in one session, with where it came from. Every row is kept (no edits).

status 'verified': the market's own policy page text (what the owner wrote).
status 'reported': a simulated person's answer that looks like a real answer. Stored with its source, never given to the Conversation agent
                   as a fact, and never used to set an owner number (the owner supplies those).
status 'unusable': a persona answer that is sandbox boilerplate, a repeat of the same words given to two different questions in one session,
                   a delegation ("ask our Ops Lead") or no answer ("I don't know"). Kept as evidence of what the market said, never used for anything.
A row is unique per (session, kind, source, question), so a retry cannot store a second copy.

Migration (no version bump): the CHECK constraint of an existing table cannot be altered, so ensure() rebuilds the table once,
in one transaction, when it does not yet allow 'unusable'. Every existing row is copied with its n.
"""
import re
import time

from operator_agent.persistence import database as db

STATUSES = ("verified", "reported", "unusable")
TABLE = """
CREATE TABLE IF NOT EXISTS market_findings (n INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL, kind TEXT NOT NULL,
  source TEXT NOT NULL, question TEXT NOT NULL DEFAULT '', answer TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('verified','reported','unusable')), at REAL NOT NULL,
  UNIQUE (session, kind, source, question))
"""
# The sandbox's own text: a practice market answers with these whatever is asked. Matched after whitespace and case are normalised.
BOILERPLATE = {
    "this is the market week practice sandbox — test every operator@1.0.0 tool and rule here.",
    "at 09:00: trainees use this 15-minute rehearsal to test start_session, deliver, idempotency and stop.",
}


def ensure():
    db.run(TABLE)
    schema = db.row("SELECT sql FROM sqlite_master WHERE type='table' AND name='market_findings'")
    if schema and "'unusable'" not in schema["sql"]:  # an existing table from before this status: rebuild it once
        with db.tx():
            db.run("ALTER TABLE market_findings RENAME TO market_findings_old")
            db.run(TABLE)
            db.run("INSERT INTO market_findings (n,session,kind,source,question,answer,status,at) "
                   "SELECT n,session,kind,source,question,answer,status,at FROM market_findings_old")
            db.run("DROP TABLE market_findings_old")


def _norm(text):
    return " ".join(str(text).split()).lower()


def is_boilerplate(answer):
    return _norm(answer) in BOILERPLATE


# A reply that hands the matter to someone else (names a team or role after a pointing verb). Not an answer.
DELEGATION = re.compile(r"\b(ask|check with|speak (?:to|with)|talk to|refer (?:this|it|you) to|send (?:this|it|you) to|get back to)\b"
                        r"[^.]{0,40}\b(ops|operations|finance|controller|lead|cfo|team|someone|colleague)\b", re.I)
# A reply that says the persona does not know yet. Not an answer.
UNANSWERED = re.compile(r"\b(i don'?t know|i do not know|not sure|no idea|i'?ll (?:get back|check|confirm|let you know)|let me (?:check|confirm)|i need to check)\b", re.I)


def classify_reply(answer, seen=()):
    """(status, reason) for one persona reply. Only an explicit answer is 'reported'; everything else is 'unusable' (kept as evidence).
    seen: the normalised answers already given to other questions in this session."""
    text = _norm(answer)
    if not text:
        return "unusable", "unanswered"
    if is_boilerplate(answer):
        return "unusable", "boilerplate"
    if text in seen:
        return "unusable", "repeat"
    if UNANSWERED.search(text):
        return "unusable", "unanswered"
    if DELEGATION.search(text):
        return "unusable", "delegation"
    return "reported", "explicit"


def record(session, kind, source, answer, status, question=""):
    """Stores one finding once. Returns True if it is new."""
    ensure()
    if status not in STATUSES:
        raise ValueError(f"unknown finding status {status!r}")
    return db.run("INSERT OR IGNORE INTO market_findings (session,kind,source,question,answer,status,at) VALUES (?,?,?,?,?,?,?)",
                  session, kind, source, question or "", answer, status, time.time()).rowcount == 1


def rows(session, status=None):
    ensure()
    return db.rows("SELECT * FROM market_findings WHERE session=? AND (? IS NULL OR status=?) ORDER BY n", session, status, status)


def for_writer(session):
    """The verified findings, as text for the Conversation agent. Only verified rows. Empty when there are none."""
    verified = rows(session, "verified") if session else []
    if not verified:
        return ""
    lines = ["", "VERIFIED MARKET FINDINGS (internal: the market's own pages. Use them to decide what we may promise; never quote them or their titles):"]
    lines += [f"- [{r['source']}] {' '.join(r['answer'].split())[:2000]}" for r in verified]
    return "\n".join(lines) + "\n"
