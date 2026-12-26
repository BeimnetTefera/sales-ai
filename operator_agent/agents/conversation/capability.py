"""Unsupported capabilities are not owner decisions. Code enforces this after the AI writes, whatever the AI wrote.

Source: the market's evidence catalogue (page evidence-catalogue, 2026-12-20: "DO NOT claim FedRAMP, HIPAA BAA, on-prem
air-gapped deployment, dedicated HSM, or 99.99% SLA") and the product card's we_cannot_say list. Both say: never claim these.

When the customer asks about one of them:
- one plain decline sentence is the answer about that capability (added if the writer did not write it);
- sentences about the owner, approvals or asking the owner are removed (they would suggest approval could enable it);
- an ASK OWNER line is removed (no owner request is made for an unsupported capability).
Anything the customer asked about that is not in this list (price, discounts, orders) is left exactly as the writer wrote it.
"""
import re

from operator_agent.policies import inbox

RESTRICTED = [
    {"name": "on-prem or air-gapped deployment", "words": r"on-?prem|on[ -]premise|air-?gapped", "say": "We cannot offer on-prem or air-gapped deployment."},
    {"name": "FedRAMP", "words": r"fed-?ramp", "say": "We cannot offer FedRAMP certification."},
    {"name": "HIPAA BAA", "words": r"hipaa", "say": "We cannot offer a HIPAA BAA."},
    {"name": "dedicated HSM", "words": r"\bhsm\b|hardware security module", "say": "We cannot offer a dedicated HSM."},
    {"name": "99.99% SLA", "words": r"99\.99", "say": "We cannot offer a 99.99% SLA."},
    {"name": "SOC 2 Type II", "words": r"soc ?2 type ?(ii|2)\b", "say": "We do not hold SOC 2 Type II."},
]
OWNER_TALK = re.compile(r"\b(owner|approv\w*|asked|checking|no answer|permission)\b", re.I)
ASK_LINE = re.compile(r"(?mi)^\W*ASK OWNER:.*$")


def asked_about(letter):
    """The restricted items the customer's newest message asks about."""
    return [r for r in RESTRICTED if re.search(r["words"], letter or "", re.I)]


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def guard(draft, letter):
    """Returns the draft with unsupported capabilities answered as plain declines. Unchanged when the customer asked about none.
    Works line by line: other code reads "QUESTION:" and "ASK OWNER:" at the start of a line, so line breaks must survive."""
    items = asked_about(letter)
    if not items:
        return draft
    lines = ASK_LINE.sub("", draft).split("\n")
    cleaned = []
    for line in lines:
        if line.lstrip().upper().startswith("QUESTION:"):
            cleaned.append(line)  # the question line belongs to the question parser; it is not an owner statement
            continue
        kept = [x for x in _sentences(line) if not OWNER_TALK.search(x)]
        if kept or not line.strip():
            cleaned.append(" ".join(kept))
    body = "\n".join(cleaned).strip()
    lead = [item["say"] for item in items if not re.search(item["words"], body, re.I)]  # the writer already named it: keep its words
    return "\n".join(lead + [body]).strip()


def hand_off(email, letter):
    """The owner gets the requirement and the written reason, whatever the customer reply says (written rule R3).
    One open item per customer and requirement (inbox.add updates it). Returns the names handed off."""
    items = asked_about(letter)
    if not items:
        return []
    names = ", ".join(item["name"] for item in items)
    inbox.add("unsupported_request", letter[:1500],
              f"They asked for {names}. Our product cannot do it, so we declined it truthfully (written rule R3). "
              "Please decide what to tell them and whether anything else can be offered.",
              email, ref=names, holds=False)
    return [item["name"] for item in items]
