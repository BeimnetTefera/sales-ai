"""Books a discovery call through the Sim Hours market tools. Only an explicit market confirmation counts as booked.

    book_call -> refuse unless the customer asked, owner and lead are given
              -> calendar_list_slots(owner)      no usable slot       -> no_slot (no booking)
              -> calendar_list_bookings()        unreadable, or lead already booked -> refused (no booking)
              -> calendar_book_call(...)         explicit ok/booked/confirmed -> booked, anything else -> not_confirmed

The owner identifier is not known in this repo: the caller passes it. Nothing is guessed.
The idempotency key is derived from lead_id and slot, so a retry sends the same key and the market answers the first result.
"""
import hashlib
import json

from operator_agent.market_door.connector import MarketError


def _result(status, slot=None, reason=""):
    return {"status": status, "slot": slot, "reason": reason}


def _first_slot(answer):
    """The first slot in a slot list answer, or None if the answer does not parse into one."""
    items = answer.get("slots") if isinstance(answer, dict) else answer
    if not isinstance(items, list) or not items:
        return None
    first = items[0]
    if isinstance(first, str) and first.strip():
        return first
    if isinstance(first, dict):
        for key in ("slot", "id", "start"):
            if isinstance(first.get(key), str) and first[key].strip():
                return first[key]
    return None


def _is_booked(answer):
    """Only an explicit confirmation counts. Anything else is not confirmed."""
    if not isinstance(answer, dict):
        return False
    if answer.get("booked") is True or answer.get("confirmed") is True or answer.get("ok") is True:
        return True
    return str(answer.get("status", "")).lower() in ("booked", "confirmed", "ok")


def idempotency_key(lead_id, slot):
    digest = hashlib.sha256(f"{lead_id}|{slot}".encode("utf-8")).hexdigest()[:32]
    return f"call-{digest}"


def book_call(market, lead_id, owner, customer_asked, attendees, detail=""):
    """Books a discovery call for lead_id with owner's calendar. Returns {status, slot, reason}.

    detail is free text for the caller's record. The calendar_book_call schema has no field for it, so it is not sent.
    """
    if customer_asked is not True:
        return _result("refused", reason="the customer did not explicitly ask for a call")
    if not isinstance(owner, str) or not owner.strip():
        return _result("refused", reason="no owner identifier given (fail closed)")
    if not isinstance(lead_id, str) or not lead_id.strip():
        return _result("refused", reason="no lead_id given")
    if not isinstance(attendees, str) or not attendees.strip():
        return _result("refused", reason="no attendees given")

    try:
        slots_answer = market.call("calendar_list_slots", {"owner": owner})
    except MarketError as err:
        return _result("not_confirmed", reason=f"slot list failed: {err}")
    slot = _first_slot(slots_answer)
    if slot is None:
        return _result("no_slot", reason="no open slot in the calendar answer")

    try:
        bookings = market.call("calendar_list_bookings", {})
    except MarketError as err:
        return _result("refused", slot=slot, reason=f"bookings could not be read: {err}")
    if not isinstance(bookings, (dict, list)):
        return _result("refused", slot=slot, reason="bookings answer is not readable")
    def _lead_ids(node):
        """Every lead id that appears as an exact value under a lead field, at any depth."""
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("lead_id", "lead") and isinstance(v, str):
                    yield v
                else:
                    yield from _lead_ids(v)
        elif isinstance(node, list):
            for v in node:
                yield from _lead_ids(v)
    if lead_id in set(_lead_ids(bookings)):  # exact match: lead "L1" must not match a booking for "L10"
        return _result("refused", slot=slot, reason="this lead already has a booking")

    key = idempotency_key(lead_id, slot)
    try:
        answer = market.call("calendar_book_call", {"lead_id": lead_id, "slot": slot,
                                                    "attendees": attendees, "idempotency_key": key})
    except MarketError as err:
        return _result("not_confirmed", slot=slot, reason=f"booking failed: {err}")
    if _is_booked(answer):
        return _result("booked", slot=slot, reason="market confirmed the booking")
    return _result("not_confirmed", slot=slot, reason="market answer did not confirm a booking")
