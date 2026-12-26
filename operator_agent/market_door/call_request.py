"""A customer who explicitly asks for a call and/or a pilot order. We record it for the owner; we never book or order.

    detect_requests(text)  -> which of the two the customer asked for (explicit words only)
    record_request(...)    -> ONE owner approval item (kind call_order_request) with the slots, the price and the decisions
    follow_up(...)         -> the truthful next step, written into the customer's chat once per request

Nothing here calls calendar_book_call or any order tool. Booking and ordering happen only after the owner approves.
"""
import re
from pathlib import Path

from operator_agent.market_door import calendar as CAL
from operator_agent.market_door import approvals, owner_decisions
from operator_agent.orchestration import events
from operator_agent.persistence import chats
from operator_agent.policies import inbox

CALL_PATTERN = re.compile(r"\b(book|schedule|set up|arrange)\b.{0,20}\bcall\b|\bcall me\b|\bdiscovery call\b", re.I)
ORDER_PATTERN = re.compile(r"\border\b.{0,40}\b(pilot|product|app)\b|\bpilot order\b|\bplace (an )?order\b", re.I)
OWNER = "p_owner"  # fallback only; the scenario owner comes from owner_decisions.owner_persona
CARD = Path(__file__).resolve().parents[2] / "registry" / "products" / "delivery-harness.yaml"


def price_in_force_cents():
    """The pilot price in force, from the product card (the owner.changed event keeps it current). Never a guess."""
    import yaml
    return int(yaml.safe_load(CARD.read_text())["price"]["amount"]) * 100
PRODUCT = "Product A pilot"
MAX_SLOTS = 10


def detect_requests(text):
    """Explicit requests only. Vague text ("Do you support air-gapped?") asks for neither."""
    text = text or ""
    return {"call": bool(CALL_PATTERN.search(text)), "order": bool(ORDER_PATTERN.search(text))}


def _slots(market):
    """The owner's open call slots. Any failure or odd shape means no slots, never a guessed slot."""
    try:
        answer = market.call("calendar_list_slots", {"owner": owner_decisions.owner_persona(market) or OWNER})
    except Exception:
        return []
    if isinstance(answer, dict):
        answer = answer.get("slots", [])
    if not isinstance(answer, list):
        return []
    return [s for s in answer if isinstance(s, str) and s.strip()][:MAX_SLOTS]


def record_request(market, email, lead_id, text, price_cents=None, product=PRODUCT):
    """Creates (or updates) ONE owner item for this customer and lead. Returns what was recorded, or None."""
    req = detect_requests(text)
    if not (req["call"] or req["order"]):
        return None
    price_cents = price_in_force_cents() if price_cents is None else price_cents
    slots = _slots(market)
    wants = " and ".join(k for k, on in (("a call", req["call"]), ("a pilot order", req["order"])) if on)
    price = f"{price_cents // 100} USD for one {product}"
    slot_line = ("Open call slots: " + ", ".join(slots) + "." if slots
                 else "No open call slot is available right now.")
    decisions = []
    if req["call"]:
        decisions.append("approve a call slot (or say none fits)" if slots else "decide when a call can happen (no slot is open)")
    if req["order"]:
        decisions.append(f"approve the pilot order at {price}")
    item_text = (
        f"Customer asked for {wants}.\n"
        f"Customer's exact request: \"{' '.join(text.split())[:1000]}\"\n"
        f"{slot_line}\n"
        f"Quoted price: {price}.\n"
        f"Decisions needed: " + "; ".join(decisions) + ". Nothing is booked or ordered until you approve."
    )
    why = f"Customer asked for {wants}; a call or an order needs your approval first."
    inbox.add("call_order_request", item_text, why, email, lead_id, holds=False,
              slots=slots, price_cents=price_cents, call=req["call"], order=req["order"], product=product)
    return {"call": req["call"], "order": req["order"], "slots": slots, "price_cents": price_cents}


def follow_up(email, event_id, recorded):
    """The truthful next step, saved once per event into the customer's chat (chats.add dedupes by id)."""
    if not recorded:
        return 0
    slot_part = ("Open call slots: " + ", ".join(recorded["slots"]) + "." if recorded["slots"]
                 else "The owner has no open call slot right now.")
    text = ("Thank you. I have passed your request for a call and a pilot order to the owner for approval. "
            f"{slot_part} Nothing is booked or ordered until the owner approves.")
    return chats.add(email, {"id": f"request-{event_id}", "from": "sales", "text": text})


def decide_call(market, session, email, lead_id, slots, attendees):
    """Sends ONE approval request to the owner for a call. Books nothing here.

    A request that fails is kept as "to send" and tried again on the next tick or owner message (see resume).
    The booking happens only after the owner's approval is read back as "approved".
    """
    slots = [s for s in (slots or []) if isinstance(s, str) and s.strip()]
    if not slots:
        return {"status": "no_slot"}
    text = (f"Discovery call request for lead {lead_id}. Open slots: {', '.join(slots)}. "
            "Approve to book the first open slot for this lead. Nothing is booked until you approve.")
    detail = {"email": email, "slots": slots, "attendees": attendees, "text": text, "attempts": 1}
    status, value = approvals.request(market, approvals.CHANNELS[0], lead_id, 0, text, session)
    if status == approvals.PENDING:
        approvals.remember(session, lead_id, "call", value, detail)
        return {"status": "pending_owner"}
    detail["error"] = value
    approvals.remember(session, lead_id, "call", approvals.unsent_key(session, lead_id, "call"), detail, status=approvals.TO_SEND)
    events.record("approval request failed", "owner", None, lead=lead_id, channel=approvals.CHANNELS[0], error=str(value)[:300])
    return {"status": "pending_owner", "error": str(value)[:200]}


def decide_order(market, session, email, lead_id, text, price_cents=None, product=PRODUCT):
    """Sends ONE approval request for a pilot order, at the price in force (never the customer's price). Orders nothing."""
    price_cents = price_in_force_cents() if price_cents is None else price_cents
    price = f"{price_cents // 100} USD for one {product}"
    body = (f"Pilot order request for lead {lead_id} at {price}. "
            f"Customer's exact request: \"{' '.join((text or '').split())[:600]}\". "
            "Approve to confirm the pilot order at this price. Nothing is ordered until you approve.")
    detail = {"email": email, "text": body, "attempts": 1, "price_cents": price_cents}
    status, value = approvals.request(market, approvals.CHANNELS[0], lead_id, price_cents, body, session)
    if status == approvals.PENDING:
        approvals.remember(session, lead_id, "order", value, detail)
        return {"status": "pending_owner"}
    detail["error"] = value
    approvals.remember(session, lead_id, "order", approvals.unsent_key(session, lead_id, "order"), detail, status=approvals.TO_SEND)
    events.record("approval request failed", "owner", None, lead=lead_id, channel=approvals.CHANNELS[0], error=str(value)[:300])
    return {"status": "pending_owner", "error": str(value)[:200]}


def send_unsent(market, session):
    """Sends again each request that failed. The channel alternates between the id and the handle, one try per call."""
    for item in approvals.unsent(session):
        detail = item["detail"]
        attempts = int(detail.get("attempts", 1))
        if attempts >= approvals.MAX_ATTEMPTS:
            continue
        channel = approvals.CHANNELS[attempts % len(approvals.CHANNELS)]
        status, value = approvals.request(market, channel, item["lead_id"], 0, detail.get("text", ""), session)
        if status == approvals.PENDING:
            approvals.mark_sent(item["approval_id"], value)
            events.record("approval request sent", "owner", None, lead=item["lead_id"], channel=channel)
        else:
            detail.update(attempts=attempts + 1, error=value)
            approvals.record_attempt(item["approval_id"], detail)
            events.record("approval request failed", "owner", None, lead=item["lead_id"], channel=channel, error=str(value)[:300])


def resume(market, session, book=None):
    """Sends unsent requests, then reads back every approval we are waiting for. Only an explicit 'approved' books."""
    send_unsent(market, session)
    results = []
    for item in approvals.waiting(session):
        status = approvals.check(market, item["approval_id"])
        if status not in (approvals.APPROVED, approvals.REJECTED):
            continue  # pending or unreadable: keep waiting, never a yes
        approvals.settle(item["approval_id"], status)
        detail = item["detail"] or {}
        email = detail.get("email")
        if item["kind"] == "order":
            # an approval is the owner's yes to the price in force; the order itself is not submitted here
            if email:
                text = ("The owner has approved the pilot order at the current price. We will confirm the start week with you."
                        if status == approvals.APPROVED else
                        "The owner has not approved the pilot order, so nothing is ordered. The owner will be in touch.")
                chats.add(email, {"id": f"order-{item['approval_id']}", "from": "sales", "text": text})
            results.append({"lead_id": item["lead_id"], "status": status})
            continue
        if item["kind"] == "call":
            if status == approvals.APPROVED and book is not None:
                result = book(item["lead_id"], detail.get("attendees"))
            else:
                result = {"status": "declined_by_owner"}
            if email:
                chats.add(email, {"id": f"booking-{item['approval_id']}", "from": "sales",
                                  "text": follow_up_for(result.get("status"), result.get("slot"))})
            results.append({"lead_id": item["lead_id"], "status": result.get("status")})
    return results


def follow_up_for(status, slots=None):
    """The customer-facing sentence for a decide_call status. Only "booked" may say a call is booked."""
    if status == "booked":
        slot = slots if isinstance(slots, str) else (slots[0] if slots else "the agreed slot")
        return f"Your discovery call is booked for {slot}."
    if status == "declined_by_owner":
        return "The owner has declined to book a call for now."
    if status == "no_slot":
        return "The owner has no open call slot right now. Nothing is booked."
    if status == "refused":
        return "We could not confirm a new booking, so nothing new is booked."
    return "Nothing is booked yet. The owner has to approve a slot first."
