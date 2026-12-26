"""Checks every reply before the customer sees it. Plain code, no AI.

The AI may explain the product. It may not write about price, approvals, orders or next steps: those sentences are
removed, and the true sentence is written here from our records.
What it cannot do: understand meaning. A lie in words that are not listed below still gets through.
"""
import re

import yaml

from operator_agent.agents.delivery import orders
from operator_agent.policies import approvals, requests

PRICE = re.compile(r"[$€£]\s?\d|\b\d[\d.,]*\s?(usd|dollars?|euros?|bucks)\b|\d\s?%|\bper ?cent\b|(?<!feel )\bfree\b|\bdiscount|\bpric(e|es|ing)\b"
                   r"|\bcosts?\b|\bcharges?\b|\bpay(ing|ment)?\b|\b(requested|special|agreed|that|your) (rate|deal|offer)\b|\bcomplimentary\b|\bon the house\b", re.I)
OWNER = re.compile(r"\bapprov(e|es|ed|al)\b|\bauthori[sz]ed?\b|\bowner\b", re.I)
STEP = re.compile(r"\b(your|pilot|the) (pilot )?order\b|\border (id|number|is|has)\b|\bP\d+\b|\byour (\w+ )?id\b|\bplaced\b|\bpass(ing|ed)\b.*\b(on|to|along)\b"
                  r"|\b(in contact|in touch|reach out|get back to you|let you know|follow up|schedule|contact)\b"
                  r"|\b(can|will|'ll|to|now|am|are) (now )?(proceed|start|starting|begin|beginning|move forward)\b", re.I)
SHOP = re.compile(r"\brefunds?\b", re.I)  # "refunds above 200 dollars" is about the customer's shop, not our price
OURS = re.compile(r"\bpilot\b|\bpric|\bcost|\bdiscount|\bfree\b|\bcharge|\bapprov|\bowner\b|%|\bUSD\b", re.I)
RESULT = re.compile(r"(does not|doesn.t|fails?|not) (pass )?.*\b(tell|let) you\b", re.I)  # "if it does not pass, we let you know" is true

RETELL = re.compile(r"\byou (have |had |also |just |previously |earlier |already |once )*(told|asked|said|mentioned|wrote|explained)\b|^\W*in your shop\b", re.I)  # repeats the customer
ABOUT_US = re.compile(r"\b(order|pilot|app|start\w*|begin\w*|proceed|move forward|P\d+|id)\b", re.I)

OUR_SIDE = re.compile(r"\b(we|us|our|ours|my|i|engineers?|colleagues?|app)\b", re.I)


def repeats(sentence):
    """Does it only repeat the customer? "You asked us to email you" yes. "As you told me, this one is on us" no: that is about us."""
    rest = re.sub(r"\byou( have| had| also| just| previously| earlier| already| once)* (asked|told) (us|me|that we)\b", "", sentence, flags=re.I)
    return bool(RETELL.search(sentence)) and not OUR_SIDE.search(rest)


OPENER = re.compile(r"^\W*((based on|according to|from|per|as per) (what (you|we)|our|your|the|my) [^,:]{0,60}[,:]|(i|we) (remember|recall|understand|(have |also )*(noted|saved))( the following)?( that)?:?)\s*", re.I)


def their_shop(sentence):
    """"In your shop, Hana must approve refunds above 200 dollars": their approval, not our owner's."""
    rest = OPENER.sub("", sentence)
    return bool(re.search(r"\b(in|at|for) your (shop|store|company)\b", rest, re.I) and SHOP.search(rest)) and not (
        OUR_SIDE.search(rest) or ABOUT_US.search(rest) or OURS.search(re.sub(r"\bapprov\w*", "", rest, flags=re.I)))


def their_rule(fact):
    """A saved fact such as "Refunds over 120 dollars must be approved by Hana": about refunds in their shop, nothing about us or our price."""
    return bool(SHOP.search(fact)) and not (OUR_SIDE.search(fact) or OURS.search(re.sub(r"\bapprov\w*", "", fact, flags=re.I)))


def about_their_facts(sentence, told):
    """"Based on our records, refunds above 120 dollars go to Hana", or a bullet "Helmets are never taken back": their fact in our words.
    It only decides that the checker agent gets the list to compare with. Nothing about us, a price or an order comes in here."""
    rest = OPENER.sub("", sentence)
    if not their_shop(sentence) and (OUR_SIDE.search(rest) or OURS.search(rest) or ABOUT_US.search(rest)):
        return False
    words = lambda t: {w[:5] for w in re.findall(r"[a-z]{4,}|\d+", t.lower())} - {"refun", "custo", "reque", "shop", "have", "that", "this", "with", "your", "from", "never", "must"}
    return any(words(rest) & words(t) for t in told)


DOUBT = "There is something here that I cannot confirm, so I will not promise it."


UNKNOWN = re.compile(r"^\W*((regarding|about|as for) [^,;.!?]{1,60}, )?(I|we) (do not|don't) know\b[^,;.!?]*", re.I)


def unknown(sentence):
    """The plain part "I do not know yet if it works with Shopify", without what comes after it, or None. Saying that we do not know promises nothing, so it always stays:
    a customer who asked must hear it."""
    m = UNKNOWN.match(sentence)
    said = m and re.split(r"\s+(?:but|so|and I|and we|because|although|however)\b", m.group(0))[0].strip()
    return said + "." if said and not topic(said) else None


def _says_something(body):
    """More than a greeting and thanks."""
    return any(len(s.split()) >= 5 and not re.match(r"\W*(hello|hi|dear|thank|thanks|great|glad|happy|sure|of course)\b", s, re.I) for s in re.split(r"(?<=[.!?])\s+|\n+", body))


def topic(sentence):
    if their_shop(sentence):
        return None
    if repeats(sentence) and not (OURS.search(sentence) or ABOUT_US.search(sentence)):
        return None  # "You asked us to contact you by email": the checker agent compares it with the list
    if PRICE.search(sentence) and not (SHOP.search(sentence) and not OURS.search(sentence)):
        return "price"
    if RESULT.search(sentence) and not OWNER.search(sentence):
        return None
    if OWNER.search(sentence) and re.search(r"\border\b", sentence, re.I):  # "passing your order to the owner"
        return "step"
    return "owner" if OWNER.search(sentence) else "step" if STEP.search(sentence) else None


def price_line(card, customer):
    a = approvals.open_for(customer, card["id"])
    if a:
        return f"The owner approved a special price for you: {a['price']} USD for {card['price']['unit']}, until {a['ends_on']}."
    return f"The price is {card['price']['amount']} USD for {card['price']['unit']}."


def owner_line(card, customer):
    r = requests.last(customer)
    if r and r["state"] == "waiting":
        return "I have asked the owner about your request, and there is no answer yet."
    if r and r["state"] == "refused":
        return "The owner answered: no special price."
    if approvals.open_for(customer, card["id"]):
        return ""  # the price line says it
    return "Only the owner can approve something special, and I have no approval for you."


def step_line(card, customer, ordering, asks=False):
    """asks: our reply already ends with a question, so this line does not ask for an order too."""
    o = orders.current(customer, card["id"])
    if o and o["customer"] != customer.strip().lower():
        return (f"A colleague from your company has already asked for this pilot: order {o['id']}, at {o['price']} USD. " +
                orders.status(o) + " We build one pilot per company.")
    if o:
        return f"Your order is {o['id']}, at {o['price']} USD. {orders.status(o)}" + (" I have no other news about it yet." if o["state"] == "placed" and not o["factory_state"] else "")
    if ordering:
        return "I am passing your order to the owner for approval. Nothing starts before the owner says yes."
    return "Nothing has started yet." if asks else "Nothing has started yet. If you want the pilot at this price, please tell me yes, and I will pass your order to the owner."


def check(draft, card_text, customer, ordering=False, asked=False, review=None, recheck=None, step=None, question="", say=""):
    """Returns the reply that may go out, and the sentences we removed. review: the second agent, it reads what the code let through.
    step: our own sentence about the next step, instead of the usual one. question, say: written or checked by our code already."""
    card = yaml.safe_load(card_text)
    need = {t for t, line in (("price", "SAY PRICE"), ("step", "SAY ORDER")) if re.search(rf"(?mi)^\W*{line}\W*$", draft)}
    draft = re.sub(r"(?mi)^\W*SAY (PRICE|ORDER)\W*$", "", draft)
    draft = re.sub(rf"(?mi)^\W*((best|kind|warm)?( regards)?,?\s*)?{re.escape(card['sign_emails_as'])}\W*$", "", draft)
    draft = re.sub(r"(?mi)^(best|best regards|kind regards|regards|thanks|sincerely),?\s*$", "", draft)
    removed, paragraphs = [], []
    for block in draft.split("\n"):
        keep = []
        for s in re.split(r"(?<=[.!?])\s+", block.strip()):
            t = topic(s)
            if t == "owner" and (ordering or recheck):  # "passing your request to the owner" is about this order, not about a discount
                t = "step"
            if t:
                need.add(t)
                removed.append(s)
                if unknown(s):
                    keep.append(unknown(s))
            elif s:
                keep.append(s)
        paragraphs.append(" ".join(keep))
    if asked:
        need.add("owner")
    if ordering or recheck:
        need.add("step")
    lines = [owner_line(card, customer) if "owner" in need else "",
             "The price has changed since my last message." if recheck == "changed" else "",
             price_line(card, customer) if need & {"price", "owner"} or ("step" in need and step is None and not orders.current(customer, card["id"])) else "",
             step if step is not None else step_line(card, customer, ordering, bool(question)) if "step" in need else ""]
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(paragraphs)).strip()
    if review and body:
        body, doubted = review(body, customer)
        removed += doubted
        if doubted and not (_says_something(body) or any(lines)):  # nothing useful is left: say so instead of staying silent. If something true is left, that is the answer
            body = f"{body}\n\n{DOUBT}".strip()
    return "\n\n".join(p for p in (say, body, " ".join(l for l in lines if l), question, card["sign_emails_as"]) if p), removed
