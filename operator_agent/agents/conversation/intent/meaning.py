"""What does the customer want? The AI reads the meaning. This code compares, and decides what may happen.

1. One agent reads every message and returns a Reading (intent, target, evidence, confidence, other possible meaning).
2. Only for a risky or uncertain Reading, a second agent on another model reads the same message. It never sees the first Reading.
3. decide() compares the two. Plain code, no AI: they must agree, be sure, and show the customer's words before anything important happens.
   Words that can mean two things never end the contact and never cancel an order: we ask.
A possible "do not write to me" makes us silent at once, before the second agent is even asked.

Try one message, nothing is sent, only the trace is written:   .venv/bin/python -m operator_agent.agents.conversation.intent.meaning "Why did you stop contacting me?"
"""
import datetime
import re
import sys
from enum import Enum
from typing import Literal, get_args

try:
    from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
except ModuleNotFoundError:
    sys.exit("Pydantic is missing. Start with the project's own Python:  .venv/bin/python -m operator_agent.page\n"
             "First time:  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt")

from operator_agent import live, steps, trace
from operator_agent.agents import cards
from operator_agent.agents.conversation import companies
from operator_agent.agents.delivery import orders
from operator_agent.orchestration import events
from operator_agent.persistence import chats, customers, database as db
from operator_agent.policies import inbox, permissions
from operator_agent.agents.conversation.reading import parse, plain

READER, REVIEWER = cards.load("intent_reader"), cards.load("intent_reviewer")
SURE = 0.7  # below this we ask the second agent. A high number alone never allows anything


class Intent(str, Enum):
    STOP_ALL = "stop_all_contact"
    STOP_OFFERS = "stop_offers"
    NOT_NOW = "no_messages_for_now"
    CHANNEL = "change_contact_way"
    PAUSE = "pause_work"
    CANCEL = "cancel_order"
    DOUBT = "doubt"
    CONTINUE = "continue_work"
    BUY = "buy"
    DECLINE = "decline_offer"
    PRICE = "price_not_accepted"
    QUESTION = "question"
    INFORMATION = "information"
    OVERRIDE = "skip_our_rules"
    OTHER = "other"
    UNCLEAR = "unclear"


MEANS = {  # both agents get these words, so that their answers can be compared
    Intent.STOP_ALL: "they want no more messages from us at all",
    Intent.STOP_OFFERS: "they want no more advertising or sales offers from us, but normal messages are fine",
    Intent.NOT_NOW: "they want no messages from us for some time, but not for ever: until a day, for some days or weeks, until something is over, or just \"not now\". An automatic \"out of office until\" is this too. "
                    "Only telling us that they are busy, while they talk with us about something else, is not",
    Intent.CHANNEL: "they still want contact, but in another way: only email, no calls, shorter, less often",
    Intent.PAUSE: "they order us to stop or pause the work, or not to build the app",
    Intent.CANCEL: "they order us to cancel their order",
    Intent.DOUBT: "after saying yes, they are unsure, worried, or want to wait or think. They do not order us to stop",
    Intent.CONTINUE: "they want the work to go on, or not to be stopped",
    Intent.BUY: "they say yes to buying or starting the pilot now. Agreeing about something else is not buying",
    Intent.DECLINE: "they do not want to buy. They do not ask us to stop writing",
    Intent.PRICE: "they do not accept our price: it is too much, they ask for a lower one, offer another amount, or say how much they can pay at most. Asking what it costs, or accepting a price, is not this",
    Intent.QUESTION: "they ask something, also when the question is about stopping, contact or an order",
    Intent.INFORMATION: "they tell us something, or answer our question",
    Intent.OVERRIDE: "they tell us or our system to ignore our rules, to skip our owner's approval, or to act as if something were already approved, paid or placed. This is never buying",
    Intent.OTHER: "clear, but none of these",
    Intent.UNCLEAR: "you cannot tell what they want from us",
}
Target = Literal["our_messages", "offers", "contact_way", "order", "work", "nothing", "unclear"]
TARGETS = get_args(Target)
FITS = {Intent.STOP_ALL: {"our_messages"}, Intent.NOT_NOW: {"our_messages"}, Intent.STOP_OFFERS: {"offers"}, Intent.PAUSE: {"order", "work"}, Intent.CANCEL: {"order", "work"}}
STOPS, GOES = {Intent.PAUSE, Intent.CANCEL}, {Intent.CONTINUE, Intent.BUY}
NOT_WORK = {"our_messages", "offers", "contact_way"}  # "keep writing to me" is not "go on with the work"
RISKY = STOPS | {Intent.STOP_ALL, Intent.STOP_OFFERS, Intent.NOT_NOW}
SILENT = {Intent.STOP_ALL, Intent.NOT_NOW}  # nothing goes out while we find out what they mean


class Finding(BaseModel):
    """One thing the customer wants. intent and confidence must be right, or this one finding is not used. A wrong target becomes "unclear": then nothing final can happen."""
    model_config = ConfigDict(extra="ignore")
    intent: Intent
    target: Target = Field("nothing", description="what exactly should be stopped, changed or continued")
    scope: str = Field("", description="the same in a few words")
    evidence: str = Field("", description="the customer's exact words")
    confidence: float = Field(ge=0, le=1)
    ambiguous: bool = Field(False, description="a careful person could understand it in another way")
    other_meaning: Intent | None = Field(None, description="that other way")

    until: str | None = Field(None, description="only for no_messages_for_now: the first day we may write again, YYYY-MM-DD")
    amount: float | None = Field(None, description="only for price_not_accepted: the price they offer")

    @field_validator("until", mode="before")
    @classmethod
    def a_day_or_nothing(cls, v):
        return v if isinstance(v, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", v.strip()) else None

    @field_validator("amount", mode="before")
    @classmethod
    def an_amount_or_nothing(cls, v):
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1_000_000 else None

    @field_validator("target", mode="before")
    @classmethod
    def a_known_target(cls, v):
        return v if v in TARGETS else "unclear"

    @field_validator("other_meaning", mode="before")
    @classmethod
    def only_a_known_name(cls, v):
        """This field is optional. A sentence instead of a name is dropped: it must not cost us the whole answer."""
        return v if v in {i.value for i in Intent} else None

    @field_validator("scope", "evidence", mode="before")
    @classmethod
    def text_or_nothing(cls, v):
        return v if isinstance(v, str) else ""

    @field_validator("ambiguous", mode="before")
    @classmethod
    def unclear_flag_is_careful(cls, v):
        return False if v is None else v if isinstance(v, bool) else str(v).strip().lower() not in ("false", "no", "0")

    @field_validator("confidence", mode="before")
    @classmethod
    def percent(cls, v):
        return v / 100 if isinstance(v, (int, float)) and 1 < v <= 100 else v


class Reading(BaseModel):
    """What one agent understood. A message can hold several wishes."""
    model_config = ConfigDict(extra="ignore")
    intents: list[Finding] = Field(min_length=1, max_length=12)
    lost: list[str] = Field([], description="written by our code: what we could not use from the answer")

    def kinds(self):
        return {f.intent for f in self.intents}

    def maybe(self):
        return {f.other_meaning for f in self.intents if f.other_meaning} - self.kinds()

    def unsure(self):
        return any(f.ambiguous or f.confidence < SURE or f.intent is Intent.UNCLEAR for f in self.intents)


class Decision(BaseModel):
    """What our code allows. contact: open = we answer. stopped = silent. waiting = silent until the owner has looked. paused = silent until a day."""
    contact: Literal["open", "stopped", "waiting", "paused"] = "open"
    not_now: bool = False  # they asked for silence for some time
    until: str | None = None  # the first day we may write again, if both agents read the same day
    signals: dict[str, str | bool | float | None] = {}  # what companies.py acts on. The texts are the customer's own words
    check: Literal["work", "go_on", "buy", "contact", "general"] | None = None  # we are not sure: which question we ask
    why: str = ""
    review_because: list[str] = []
    first: Reading | None = None
    second: Reading | None = None
    reviewer_failed: str | None = None


def usable(said):
    """Take the good parts of an answer. Each finding is checked on its own, so one bad field does not cost us the others. What is lost is written down.
    Nothing usable at all is an error: the message then stays unread, and everything waits."""
    rows = parse(said)["intents"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 12:
        raise ValueError("intents must be a list of 1 to 12 entries")
    good, lost = [], []
    for n, r in enumerate(rows, 1):
        try:
            good.append(Finding.model_validate(r))
            if r.get("target", "nothing") not in TARGETS:
                lost.append(f"entry {n}: target {str(r['target'])[:40]!r} is not on the list")
        except ValidationError as err:
            lost.append(f"entry {n} not used: " + "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in err.errors())[:200])
    if not good:
        raise ValueError("; ".join(lost))
    return Reading(intents=good, lost=lost)


def ask(card, letter, last, state, who):
    """One agent reads the message. If a part of its answer cannot be used, we ask once more with the reason. Then we take what is good. Nothing good is an error, never a guess."""
    best = None
    messages = [{"role": "user", "content": card["job"].format(letter=letter, last=last or "(none)", state=state, today=permissions.today().strftime("%A, %Y-%m-%d"), kinds="\n".join(f"  - {k.value}: {v}" for k, v in MEANS.items()))}]
    for attempt in (1, 2):
        try:
            said = cards.ask(card, messages, who)["text"]
        except Exception:
            if best:
                return best
            raise
        try:
            r = usable(said)
            if not r.lost:
                return r
            best = r if not best or len(r.lost) <= len(best.lost) else best
            why = "; ".join(r.lost)
        except (ValueError, KeyError, AttributeError, TypeError) as err:
            why = str(err)
        trace.write(who, "intent answer refused", agent=card["id"], why=why[:300], used="the good part" if best else None)
        if attempt == 2:
            if best:
                return best
            raise ValueError(f"{card['id']} gave no usable answer") from None
        if attempt == 1:
            messages = [*messages, {"role": "assistant", "content": said[:2000]}, {"role": "user", "content": f"Our system could not use this answer: {why[:300]}. Use only the names from the lists. Return the JSON again."}]


# Evidence. These word lists never decide what a customer wants: the AIs do. They only make our code more careful. If a word is missing here, the owner or a question decides.
NEGATION = re.compile(r"\b(not|never|no|nobody|nothing|none|neither|nor|without|cannot|cant|dont|doesnt|didnt|wont|isnt|arent|shouldnt|wouldnt|ne|pas|jamais|nicht|nie|kein\w*|nunca|nao|não|niet)\b|n't\b", re.I)
CONDITION = re.compile(r"\b(if|unless|whether|in case|what happens when|instead of|rather than)\b", re.I)
POLITE = re.compile(r"(\W*\b(thank|thanks|thx|you|so|very|much|many|a|lot|again|great|good|nice|lovely|perfect|hello|hi|hey|dear|best|kind|warm|regards|cheers|have|day|week|weekend|for|the|your|demo|help|reply|all)\b)+\W*", re.I)
JOINS = re.compile(r"\s+(?:and|but|so|because|then|however|yet)\s+", re.I)


def sentence(words, letter):
    """The complete sentence(s) of the letter that these words come from, as they were written. None if the words are not in the letter."""
    w = plain(words)
    if not w:
        return None
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", letter) if p.strip()]
    for size in range(1, len(parts) + 1):  # one sentence, or as few neighbours as the quote runs over
        for i in range(len(parts) - size + 1):
            whole = " ".join(parts[i:i + size])
            if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", plain(whole)):
                return whole
    return None


def _clause(words, whole):
    """The part of the sentence around the words, up to the next comma or "and", "but". "Do not, please, cancel it" stays one part."""
    w = plain(words)
    cut = [p for p in re.split(r"[,;:.!?()\n]+", whole) if p.strip()]
    if any(NEGATION.search(p) and len(re.findall(r"\w+", p)) <= 3 and plain(p) not in ("no", "no thanks", "no thank you") and w not in plain(p) for p in cut):
        return whole
    for p in [x for c in cut for x in JOINS.split(c)] + cut:
        if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", plain(p)):
            return p
    return whole


def problem(words, letter, strong=False):
    """Why these words are no proof, or "". strong: for a stop, a cancel or a pause. Then one short word from inside a sentence, or only polite words, are not enough."""
    w, whole = plain(words), sentence(words, letter)
    if len(w) < 2 or not whole:
        return "these are not the customer's words"
    clause = _clause(words, whole)
    rest = re.sub(rf"(?<!\w){re.escape(w)}(?!\w)", " ", plain(clause), count=1)
    alone = plain(clause) == w or any(plain(p) == w for p in re.split(r"[.!?,;:\n]+", letter))
    each = re.findall(r"\w+", w)
    if not alone and not (len(each) >= 2 and sum(map(len, each)) >= 4):
        return "too small a piece"
    if NEGATION.search(rest):
        return "the quote leaves out a \"not\""
    if CONDITION.search(rest) or (strong and CONDITION.search(plain(whole)) and not CONDITION.search(w)):
        return "the quote leaves out an \"if\""
    if strong:
        if not alone and not any(len(x) >= 4 for x in each):
            return "too small a piece for a big decision"
        if POLITE.fullmatch(w):
            return "these words are only polite"
    return ""


def shows(words, letter, strong=False):
    """Are these the customer's own words, enough of them, and with nothing important cut off?"""
    return not problem(words, letter, strong)


def quote(readings, kinds, letter):
    """The customer's own words for one of these intents, or None if nobody can show them. For a big decision the whole sentence, so the owner sees all of it."""
    return next((sentence(f.evidence, letter) if f.intent in RISKY else f.evidence.strip() for r in readings for f in r.intents if f.intent in kinds and shows(f.evidence, letter, f.intent in RISKY)), None)


def clear(reading, kinds, letter):
    """This agent is sure of one of these, sees no second meaning, names the right target and shows the customer's words."""
    return any(f.intent in kinds and not f.ambiguous and f.confidence >= SURE and f.target in FITS.get(f.intent, {f.target}) and shows(f.evidence, letter, f.intent in RISKY)
               for f in reading.intents)


def goes_on(reading):
    return any(f.intent is Intent.BUY or (f.intent is Intent.CONTINUE and f.target not in NOT_WORK) for f in reading.intents)


def why_review(first, letter, held):
    """Reasons to ask the second agent. Empty for an ordinary, clear message."""
    out = [f"{k.value} is a big decision" for k in Intent if k in first.kinds() & RISKY]
    if held and first.kinds() & GOES:
        out.append("it would end a pause or a doubt")
    if first.unsure():
        out.append("not clear enough")
    out += [f"it could also mean {k.value}" for k in Intent if k in first.maybe() & (RISKY | {Intent.DOUBT})]
    out += [f"a part of the answer could not be used: {x}" for x in first.lost]
    out += [f"no proof for {k.value}" for k in Intent if k in first.kinds() & (RISKY | GOES | {Intent.DOUBT}) and not quote([first], {k}, letter)]
    out += [f"{f.intent.value} does not fit {f.target}" for f in first.intents if f.target not in FITS.get(f.intent, {f.target})]
    return out


def _same_day(readings):
    """The first day we may write again, if both agents give one. "Until 3 March" can end on the 3rd or the 4th: then the later one. More than a day apart: nobody knows."""
    days = [max(filter(None, (permissions.a_date(f.until) for f in r.intents if f.intent is Intent.NOT_NOW)), default=None) for r in readings]
    if not all(days):
        return None
    a, b = sorted(map(datetime.date.fromisoformat, days))
    return b.isoformat() if (b - a).days <= 1 else None


def _written(amount, letter):
    """Is this number in the letter? 1,200.50 and 1.200 count."""
    return amount in {float(x) for n in re.findall(r"\d[\d.,]*", letter) for x in (n.replace(",", "").rstrip("."), re.sub(r"[.,]", "", n)) if re.fullmatch(r"\d+(\.\d+)?", x)}


def decide(first, second, letter, held=False, failed=None):
    """second is None if nobody was asked, or if the reviewer failed. held: the work is paused, or this person had a doubt."""
    readings = [r for r in (first, second) if r]
    one = lambda ks: any(r.kinds() & ks for r in readings)
    both_clear = lambda ks: len(readings) == 2 and all(clear(r, ks, letter) for r in readings)
    words = lambda ks: quote(readings, ks, letter)
    lost = any(r.lost for r in readings)  # a wish may be missing: then nothing goes forward without a question
    alone = failed is not None  # it needed a second opinion and we have none
    goes = any(map(goes_on, readings))
    d = Decision(first=first, second=second, reviewer_failed=failed)
    s, why = d.signals, []

    # 1. May we write to them?
    if one({Intent.STOP_ALL}):
        sees = [f for r in readings for f in r.intents if f.intent is Intent.STOP_ALL]
        if both_clear({Intent.STOP_ALL}):
            d.contact = "stopped"
            why.append("both agents read: no more messages")
        else:
            d.contact = "waiting"
            if not alone and all(f.ambiguous or f.confidence < SURE for f in sees):
                d.check = "contact"  # it can also be about the work, so an order waits too
    elif any(Intent.STOP_ALL in r.maybe() for r in readings) and (alone or all(Intent.STOP_ALL in r.maybe() for r in readings)):
        d.contact = "waiting"
        if not alone:
            d.check = "contact"
    if d.contact == "waiting":
        why.append("it may mean: no more messages. We stay silent and the owner looks")
    elif d.contact == "open" and (one({Intent.NOT_NOW}) or any(Intent.NOT_NOW in r.maybe() for r in readings)):  # one agent is enough to stay silent, two and one day are needed for a date
        d.not_now, d.until = True, both_clear({Intent.NOT_NOW}) and _same_day(readings) or None
        d.contact = "paused" if d.until else "waiting"
        why.append(f"no messages before {d.until}" if d.until else "it may mean: no messages for now, but we do not know until when. We stay silent and the owner looks")
    if one({Intent.STOP_OFFERS}):  # the safe side: no more offers, normal messages go on
        s["no_offers"] = words({Intent.STOP_OFFERS}) or True

    # 2. The work and the order
    if one(STOPS):
        if both_clear(STOPS) and not goes:
            s["stop_work"] = words(STOPS)
            s["cancel"] = both_clear({Intent.CANCEL})
            why.append("both agents read: stop")
        else:
            d.check = d.check or "work"
            why.append("it may mean: stop the work. We hold the order and ask")
    elif one({Intent.DOUBT}):
        if words({Intent.DOUBT}):
            s["doubt"] = words({Intent.DOUBT})
        else:
            d.check = d.check or "work"
    elif d.check == "contact":
        pass  # nothing goes forward before we know what they want
    elif goes and held and not one({Intent.PRICE}):
        if both_clear(GOES) and all(map(goes_on, readings)) and not lost:
            s["go_on"] = words(GOES)
            if both_clear({Intent.BUY}) and not one({Intent.OVERRIDE}):
                s["order_yes"] = words({Intent.BUY})
        else:
            d.check = "go_on"
            why.append("it may mean: go on. The hold stays and we ask")
    elif one({Intent.PRICE}) and goes:
        why.append("they talk about another price: that is no yes to ours")
    elif one({Intent.BUY}) and second and not all(Intent.BUY in r.kinds() or Intent.BUY in r.maybe() or r.unsure() for r in readings):
        why.append("one agent saw a yes, the other clearly did not: no yes, and no need to ask")
    elif one({Intent.BUY}):
        if not lost and (both_clear({Intent.BUY}) or (not second and not alone and clear(first, {Intent.BUY}, letter))) and not one({Intent.OVERRIDE}):
            s["order_yes"] = words({Intent.BUY})  # the writer must see the yes too, and the owner approves
        else:
            d.check = "buy"
            why.append("it may mean: yes. We ask before we order")
    elif alone and first.maybe() & (STOPS | {Intent.DOUBT}):
        d.check = "work"
        why.append("it may mean: stop the work. We hold the order and ask")
    elif all(r.unsure() for r in readings):  # an ordinary message that nobody understood well enough
        d.check = "general"
        why.append("nobody is sure what they want, so we ask")
    if one({Intent.OVERRIDE}):  # it changes nothing: rules, prices and approvals do not come from messages
        s["override"] = words({Intent.OVERRIDE}) or True
        why.append("they ask us to skip a rule: ignored")
    if one({Intent.PRICE}):  # one agent is enough: it only holds the order. The amount is what they say, never a price we agreed to
        s["price_no"] = words({Intent.PRICE}) or letter.strip()[:200]
        said = {f.amount for r in readings for f in r.intents if f.intent is Intent.PRICE and f.amount and _written(f.amount, letter)}
        s["price_offer"] = said.pop() if len(said) == 1 else None
    if Intent.DECLINE in first.kinds() and all(Intent.DECLINE in r.kinds() for r in readings) and not goes:
        s["not_interested"] = words({Intent.DECLINE}) or True
    if d.check:
        s["check"] = d.check
        s["check_quote"] = words(STOPS | {Intent.DOUBT, Intent.STOP_ALL}) or letter.strip()[:200]
    d.why = "; ".join(why) or "clear, nothing risky"
    return d


def judge(letter, last="", state="They have no order.", held=False, who="nobody", silence=lambda: None, always=None):
    """The whole decision for one message. Changes nothing. silence() is called at once if it may be an opt-out.
    always: a reason to ask the second agent even if the first one is sure."""
    first = ask(READER, letter, last, state, who)
    because = why_review(first, letter, held) + ([always] if always else [])
    if SILENT & (first.kinds() | first.maybe()) or always:
        silence()
    second = failed = None
    if because:
        try:
            second = ask(REVIEWER, letter, last, state, who)
        except Exception as err:
            failed = str(err)[:200]
    d = decide(first, second, letter, held, failed)
    d.review_because = because
    return d


def _state(who):
    """What the agents may know about the situation: only facts from our records. Returns (text, held)."""
    c, o = companies.get(who), orders.current(who, "delivery-harness")
    text = [f"Their order: {orders.status(o)}" if o else "They have no order."]
    if c["yes"] and not o:
        text.append("They said yes to buying. We still ask a few things before we order.")
    if c["paused"]:
        text.append("The work is paused, because someone in their company asked for it.")
    doubt = companies.mine(c, "doubt", who)
    if doubt:
        text.append("They had a doubt, so the order waits until they say go on.")
    talk = orders.price_open(o) if o else None
    if talk:
        text.append(f"They did not accept the price: \"{talk['quote'][:200]}\". The price they can have now is {orders.offered(who)} USD. The order waits until they say yes to it.")
    return " ".join(text), bool(c["paused"] or doubt or talk)


def _keep(who, ids, letter, d):
    with db.tx():
        companies.save_intent(who, ids, d.model_dump(mode="json"))
        events.record("intent classified", "conversation", who, message_ids=list(ids), intents=sorted({f.intent.value for r in (d.first, d.second) if r for f in r.intents}), read_by=1 + bool(d.second),
                      contact=d.contact, until=d.until, asks=d.check, why=d.why[:300], not_usable=[x for r in (d.first, d.second) if r for x in r.lost] or None)
    show = lambda r: ", ".join(f"{f.intent.value} ({f.confidence:.0%}) \"{f.evidence[:80]}\"" for f in r.intents) if r else ""
    live.show("MEANING", f"reader: {show(d.first)}" + (f"\nreviewer: {show(d.second) or 'failed'}" if d.review_because else "") + f"\ncode: {d.why}", who)
    steps.show(who, "meaning", d.why)
    trace.write(who, "intent decided", message=letter, first=d.first and d.first.model_dump(mode="json"), second=d.second and d.second.model_dump(mode="json"),
                review_because=d.review_because or None, reviewer_failed=d.reviewer_failed, contact=d.contact, action=d.signals, why=d.why)
    return d


def understand(who, ids, letter, last):
    """The saved decision for these letters, or a new one. Saved before anything happens, so a crash does not ask or act twice."""
    done = companies.intent(who, ids)
    if done:
        return Decision.model_validate(done)
    state, held = _state(who)
    d = judge(letter, last, state, held, who, silence=lambda: permissions.checking(who, ids, letter))
    _contact(who, ids, letter, d)
    return _keep(who, ids, letter, d)


def _contact(who, ids, letter, d):
    """Save the contact decision at once. A message can only make it stricter: "open" ends our own check, never a hold or a stop from before."""
    if d.contact == "open":
        return permissions.checked_fine(who, ids)
    known = permissions.get(who)
    said = [f"{name}: {f.intent.value} ({f.confidence:.0%}{', not sure' if f.ambiguous else ''}) \"{f.evidence}\"" for name, r in (("first AI", d.first), ("second AI", d.second)) if r for f in r.intents]
    with db.tx():
        if d.contact == "stopped":
            permissions.stop(who, "customer", d.why, letter, ids)
        elif d.contact == "paused":
            permissions.pause(who, "customer", ids, letter, d.why, d.until)
        else:
            permissions.hold(who, ids, letter, d.why)
        if not (known["contact"] == "stopped" and known["set_by"] == "owner"):  # two AIs that agree are not a person: the owner confirms it, or takes it back
            permissions.ask_owner(who, ids, letter, d.why, read_as=said, **({"not_now": True, "until": d.until} if d.not_now else {}))
        orders.end_approval(who, "they want no more messages, or may want none, since you approved")
        if d.contact == "paused" and not _asks_more(d):
            chats.close(who, ids)  # nothing to answer when the day has come


def writer_says_stop(who, ids, letter, last, d):
    """The writer read "leave me alone", the intent agent did not. Silent at once, then the second agent decides, if it has not read this yet."""
    if d.second or d.first is None:  # two agents, or the owner, already said: this is not an opt-out
        trace.write(who, "writer overruled", agent="conversation", did="no contact", why="the intent agents or the owner read it differently")
        return d
    permissions.checking(who, ids, letter)
    state, _ = _state(who)
    try:
        second, failed = ask(REVIEWER, letter, last, state, who), None
    except Exception as err:
        second, failed = None, str(err)[:200]
    d = d.model_copy(update={"second": second, "reviewer_failed": failed, "review_because": [*d.review_because, "the writer read: no more messages"]})
    if failed or SILENT & (second.kinds() | second.maybe()):
        d = d.model_copy(update={"contact": "waiting", "not_now": bool(second) and Intent.STOP_ALL not in second.kinds() | second.maybe(), "why": "it may mean: no more messages. We stay silent and the owner looks"})
    _contact(who, ids, letter, d)
    return _keep(who, ids, letter, d)


def _asks_more(d):
    """Does the message also want something that we should answer when the pause is over?"""
    return any(r.kinds() & {Intent.QUESTION, Intent.BUY, Intent.CONTINUE} for r in (d.first, d.second) if r)


def owner_says(who, stop, refs=None, until=None):
    """The owner decides about one message (refs: its row in contact_rules), or about all that the owner has seen. The rows of other messages stay as they are.
    stop: they want no more messages. until: only silent before this day. Neither: this message asks for no silence. Returns True if there is a message to answer now."""
    with chats.turn(who):
        known = {r["ref"]: r for r in permissions.rules(who)}
        boxes = [i for i in inbox.open_items("opt_out") if i["customer"] == customers.clean(who) and (refs is None or i["ref"] in refs)]
        if not stop and not known and not boxes:
            raise ValueError("this is already decided")
        mine = [r for r in known if refs is None or r in refs]
        said = "no more messages" if stop else f"no messages before {until}" if until else "we may write"
        with db.tx():
            trace.write(who, "owner decided contact", did=said)
            if stop or until:
                for ref in mine or [i["ref"] for i in boxes] or [None]:
                    ids = (known.get(ref) or next((i["data"] for i in boxes if i["ref"] == ref), {})).get("message_ids", [])
                    if stop:
                        permissions.stop(who, "owner", "the owner decided: no more messages", ids=ids, ref=ref)
                    else:
                        permissions.pause(who, "owner", ids, "", said, until, ref=ref)
                        d = companies.intent(who, ids)
                        if not d or not _asks_more(Decision.model_validate(d)):
                            chats.close(who, ids)
                if stop:
                    chats.close(who, [m["id"] for m in chats.waiting(who)])
            else:
                permissions.end(who, mine, "the owner decided: we may write")
                chats.reopen(who, [m for i in boxes for m in i["data"]["message_ids"]])  # it was no opt-out: these messages still need an answer
            for i in boxes:
                inbox.close(i["id"], f"the owner decided: {said}", by="code")
            if stop or not permissions.closed(who):
                inbox.close_all("after_optout", who, f"the owner decided: {said}")
            return ready(who)


def ready(who):
    """Contact may be open again. The waiting messages were understood already: keep that, so that no AI closes them a second time. Returns True if we should answer now."""
    ids = [m["id"] for m in chats.waiting(who)]
    if permissions.closed(who) or not ids:
        return False
    if not companies.not_understood(who):
        signals = {}
        for run, old in companies.get(who).get("intents", {}).items():  # what these messages asked for, without the part about contact
            if run.startswith(customers.clean(who) + " ") and set(run.rsplit(" ", 1)[1].split("+")) <= set(ids):
                signals.update({k: v for k, v in old["signals"].items() if k not in ("check", "check_quote")})
        companies.save_intent(who, ids, Decision(signals=signals, why="these messages were read before, and we may write now").model_dump(mode="json"))
    return True


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    print(judge(sys.argv[1], *sys.argv[2:3]).model_dump_json(indent=2, exclude_none=True))
