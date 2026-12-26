"""Owner approvals through the market's team-chat approval tool.

Rules (from the scenario and the owner's written rules):
- The subject is the prospect's exact lead id as the CRM shows it (e.g. c6, never c6:1).
- Order details go in the reason. amount is money only, in minor units (4,500 USD = 450000).
- Only 'approved' is a yes. 'pending', 'rejected', unknown or missing is never a yes.
- The channel is never guessed: with no configured channel nothing is sent.
"""
import hashlib
import re

APPROVED = "approved"
REJECTED = "rejected"
PENDING = "pending"
NO_CHANNEL = "no_channel"
BAD_SUBJECT = "bad_subject"
ERROR = "error"

LEAD_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
REASON_MAX = 2000


def _key(*parts):
    return "appr-" + hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:48]


def _unwrap(answer):
    """The market answers with {ok, data:{status, response}} or {ok, data}. Return the inner dict."""
    data = answer.get("data", answer) if isinstance(answer, dict) else {}
    if isinstance(data, dict) and isinstance(data.get("response"), dict):
        return data["response"]
    return data if isinstance(data, dict) else {}


REQUEST_TIMEOUT = 25  # under the 30 s reply window of one event; a slower owner answer is read back later


def request(market, channel, lead_id, amount_cents, reason, session):
    """Ask the owner to approve one amount for one prospect. Returns (PENDING, approval_id) or (ERROR, why)."""
    if not channel:
        return NO_CHANNEL, "no channel"
    if not isinstance(lead_id, str) or not LEAD_ID.match(lead_id):
        return BAD_SUBJECT, f"subject {lead_id!r} is not an exact lead id"  # e.g. c6:1 is refused
    if not isinstance(amount_cents, int) or amount_cents < 0:
        return ERROR, "amount must be money in minor units"
    reason = (reason or "").strip()[:REASON_MAX]
    if not reason:
        return ERROR, "empty reason"
    try:
        answer = market.call("teamchat_request_approval", {
            "channel": channel,
            "subject": lead_id,
            "amount": amount_cents,
            "reason": reason,
            "idempotency_key": _key(session, lead_id, amount_cents, reason),
        }, timeout=REQUEST_TIMEOUT)
    except Exception as err:
        return ERROR, f"{type(err).__name__}: {str(err)[:200]}"
    body = _unwrap(answer)
    approval_id = body.get("approval_id") or body.get("id")
    if not approval_id:
        return ERROR, f"no approval_id in the answer: {str(answer)[:200]}"  # the shape we did not expect, kept for diagnosis
    return PENDING, str(approval_id)


def check(market, approval_id):
    """Read the decision. Anything other than an explicit 'approved' is not a yes."""
    if not approval_id:
        return PENDING
    try:
        body = _unwrap(market.call("teamchat_get_approval", {"approval_id": approval_id}, timeout=15))
    except Exception:
        return ERROR
    status = str(body.get("status", "")).lower()
    if status == APPROVED:
        return APPROVED
    if status == REJECTED:
        return REJECTED
    return PENDING


def may_order(status):
    """Only an explicit approval lets us place an order."""
    return status == APPROVED


# ---------------------------------------------------------------- what we are waiting for (survives restarts)
# The owner's channel: the world's Slack channel id whose handle is #owner-approvals (verified read-only).
CHANNEL = "owner_slack"
MAX_ATTEMPTS = 10  # a failed request is retried on later events, this many times at most


def unsent_key(session, lead_id, kind):
    import hashlib
    return "unsent-" + hashlib.sha256(f"{session}|{lead_id}|{kind}".encode()).hexdigest()[:40]

TABLE = """CREATE TABLE IF NOT EXISTS market_approvals (
  approval_id TEXT PRIMARY KEY, session TEXT NOT NULL, lead_id TEXT NOT NULL, kind TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', at REAL NOT NULL)"""


def ensure_table():
    from operator_agent.persistence import database as db
    db.run(TABLE)


TO_SEND = "to_send"  # the request failed: kept, and sent again on the next tick or owner message
CHANNELS = ("owner_slack", "owner-approvals")  # tried in turn: the id first, then the handle


def remember(session, lead_id, kind, approval_id, detail, status=PENDING):
    import json, time
    from operator_agent.persistence import database as db
    ensure_table()
    db.run("INSERT OR REPLACE INTO market_approvals (approval_id,session,lead_id,kind,detail,status,at) VALUES (?,?,?,?,?,?,?)",
           str(approval_id), session, lead_id, kind, json.dumps(detail), status, time.time())


def unsent(session):
    """Requests that failed and are still to be sent, with their saved text and attempts."""
    import json
    from operator_agent.persistence import database as db
    ensure_table()
    return [{"approval_id": r["approval_id"], "lead_id": r["lead_id"], "kind": r["kind"], "detail": json.loads(r["detail"] or "{}")}
            for r in db.rows("SELECT approval_id, lead_id, kind, detail FROM market_approvals WHERE session=? AND status=?", session, TO_SEND)]


def mark_sent(old_key, approval_id):
    from operator_agent.persistence import database as db
    ensure_table()
    db.run("UPDATE market_approvals SET approval_id=?, status=? WHERE approval_id=?", str(approval_id), PENDING, old_key)


def record_attempt(old_key, detail):
    import json
    from operator_agent.persistence import database as db
    ensure_table()
    db.run("UPDATE market_approvals SET detail=? WHERE approval_id=?", json.dumps(detail), old_key)


def waiting(session):
    """Approval requests we sent and have not yet seen decided, as dicts."""
    import json
    from operator_agent.persistence import database as db
    ensure_table()
    out = []
    for row in db.rows("SELECT approval_id, lead_id, kind, detail FROM market_approvals WHERE session=? AND status=?", session, PENDING):
        out.append({"approval_id": row["approval_id"], "lead_id": row["lead_id"], "kind": row["kind"],
                    "detail": json.loads(row["detail"] or "{}")})
    return out


def settle(approval_id, status):
    from operator_agent.persistence import database as db
    ensure_table()
    db.run("UPDATE market_approvals SET status=? WHERE approval_id=?", status, str(approval_id))
