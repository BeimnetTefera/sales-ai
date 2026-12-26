"""One file per company: its people, and the form with what they told us. Every answer keeps who said it, when, and their exact words.

The AI only reads and words questions. This code decides: which box is asked next, that two colleagues who disagree must agree
themselves, that "stop the work" pauses the company, and that an order waits until all of that is clear.
"""
import json
import re
import time
import uuid
from pathlib import Path

import yaml

from operator_agent import steps, trace
from operator_agent.agents import cards
from operator_agent.agents.conversation import package
from operator_agent.orchestration import events
from operator_agent.persistence import customers, database as db
from operator_agent.policies import inbox, permissions, requests

ROOT = Path(__file__).resolve().parents[3]
FORM = yaml.safe_load((ROOT / "registry" / "form.yaml").read_text())
BOXES, FILLER = FORM["boxes"], cards.load("form_filler")
PUBLIC, key = customers.PUBLIC, customers.company_of
VAGUE = re.compile(r"\b(i|we|you|it|this|that|the|a|an|one|your|my|our|me|us|to|for|of|and|okay|ok|yes|please|want|need|would|like|do|make|build|start|get|have|buy|work|works|custom|small|new|product|products|app|apps|pilot|tool|software|system|solution|something|agreed)\b|\W", re.I)
DECIDES = re.compile(r"\b(only|just|alone|myself|decid\w*|approv\w*|boss|owner|co-?owner|partner|manager|director|nobody|no ?one|anyone|everyone|sign\w*)\b", re.I)


def _all():
    return {r["key"]: json.loads(r["data"]) for r in db.rows("SELECT * FROM companies ORDER BY key")}


def _empty():
    return {"people": [], "boxes": {}, "paused": None, "yes": None, "read": {}, "letters": []}


def get(person):
    r = db.row("SELECT data FROM companies WHERE key=?", key(person))
    return json.loads(r["data"]) if r else _empty()


def _put_file(name, company):
    db.run("INSERT INTO companies VALUES (?,?) ON CONFLICT(key) DO UPDATE SET data=excluded.data", name, json.dumps(company, ensure_ascii=False))


def _save(person, company):
    _put_file(key(person), company)


def merge(domain, people):
    """We now have evidence that these people are one company: one file from their files. Two different answers become a disagreement, which they settle themselves."""
    names = [domain, *people]
    files = [json.loads(r["data"]) for n in names if (r := db.row("SELECT data FROM companies WHERE key=?", n))]
    out = _empty()
    for c in files:
        out["people"] += [p for p in c["people"] if p not in out["people"]]
        for part in ("read", "intents", "acted"):
            out.setdefault(part, {}).update(c.get(part, {}))
        out["letters"] += c["letters"]
        for what in ("paused", "doubt"):
            _set_asked(out, what, _asked(out, what) + _asked(c, what))
        for one in ("yes", "declined", "qualified"):
            if c.get(one):
                out[one] = out.get(one) or c[one]
        for n, b in c["boxes"].items():
            old = out["boxes"].get(n)
            if not old or old["state"] not in ("answered", "disagree"):
                out["boxes"][n] = b if b["state"] in ("answered", "disagree") or not old else old
            elif old["state"] == b["state"] == "answered" and not same(old["value"], b["value"]):
                was, new = ({k: x[k] for k in ("value", "quote", "by", "at")} for x in (old, b))
                out["boxes"][n] = {"state": "disagree", "sides": [was, new], "tries": 0, "before": old["before"] + b["before"], "value": f"{was['value']} / {new['value']}", "at": new["at"]}
    for n in names:
        db.run("DELETE FROM companies WHERE key=?", n)
    if files:
        _put_file(domain, out)


def split(name, c):
    """There is no evidence that these people are one company: each gets a file with only what they said themselves."""
    db.run("DELETE FROM companies WHERE key=?", name)
    for p in c["people"]:
        mine_only = lambda part: {k: v for k, v in c.get(part, {}).items() if k.startswith(p + " ")}
        out = {**_empty(), "people": [p], "read": mine_only("read"), "intents": mine_only("intents"), "acted": mine_only("acted"), "letters": [m for m in c["letters"] if m["to"] == p]}
        for what in ("paused", "doubt"):
            _set_asked(out, what, [{k: v for k, v in r.items() if k != "others"} for r in _asked(c, what) if r["by"] == p])
        if c.get("yes") and c["yes"]["by"] == p:
            out["yes"] = c["yes"]
        if c.get("declined"):
            out["declined"] = c["declined"]
        for n, b in c["boxes"].items():
            side = next((s for s in b.get("sides", []) if s["by"] == p), None)
            if side:
                out["boxes"][n] = {**side, "state": "answered", "tries": 0, "before": [], **({"ok": False} if n == "approver" else {})}
            elif b.get("by") == p:
                others = any(x.get("by") != p for x in b["before"])  # a value that two people wrote together: keep only this person's words
                out["boxes"][n] = {**b, "before": [x for x in b["before"] if x.get("by") == p], **({"value": b["quote"]} if others else {})}
        _put_file(p, out)


def _join(c, who):
    if who not in c["people"]:
        c["people"].append(who)


def _run(who, ids):
    return who.strip().lower() + " " + "+".join(ids)  # letter numbers are only unique for one person


# A pause, a cancel wish or a doubt belongs to the person who said it. Several people can each have one.
# c["paused"] and c["doubt"] show the first one. The others wait behind it in "others".

def _asked(c, what):
    first = c.get(what)
    return [first, *first.get("others", [])] if first else []


def _set_asked(c, what, rows):
    c[what] = {**{k: v for k, v in rows[0].items() if k != "others"}, **({"others": rows[1:]} if rows[1:] else {})} if rows else None


def _hold(c, what, who, row):
    rows, new = _asked(c, what), {"by": who, "at": time.time(), **row}
    mine = next((i for i, r in enumerate(rows) if r["by"] == who), None)
    if mine is None:
        rows.append(new)
    else:
        rows[mine] = {**new, **({"cancel": True} if rows[mine].get("cancel") or new.get("cancel") else {})}
    _set_asked(c, what, rows)


def _let_go(c, what, who):
    """Take away this person's own hold. Returns True if they had one."""
    rows = _asked(c, what)
    keep = [{k: v for k, v in r.items() if k != "others"} for r in rows if r["by"] != who]
    _set_asked(c, what, keep)
    return len(keep) < len(rows)


def mine(c, what, who):
    return next((r for r in _asked(c, what) if r["by"] == who.strip().lower()), None)


def _tell(c, people, text, run=None):
    for p in people:
        c["letters"].append({"id": f"company-{uuid.uuid4().hex[:10]}", "to": p, "text": text, **({"run": run} if run else {})})


SAME_APP = "Is this the same app your colleague asked for, or do you need something different?"


def same(a, b):
    """The same answer? Same numbers, or the same words."""
    na, nb = re.findall(r"\d+", a), re.findall(r"\d+", b)
    return na == nb if na or nb else a.strip().lower() == b.strip().lower()


def _put(c, who, item):
    """One answer into its box. Returns a line for the customer if it settled a disagreement."""
    name, old = item["box"], c["boxes"].get(item["box"])
    new = {"value": item["value"], "quote": item["quote"], "by": who, "at": time.time()}
    tries = old["tries"] if old else 0
    fresh = {**new, "state": item["state"], "tries": tries, "before": old["before"] if old else [], **({"ok": item.get("ok") is True} if name == "approver" else {})}
    if old and old["state"] == "disagree":
        sides = old["sides"]
        others = [s for s in sides if s["by"] != who]
        if item["state"] == "answered" and (item.get("agreed") is True or (others and any(s["by"] == who for s in sides) and any(same(s["value"], new["value"]) for s in others))):
            c["boxes"][name] = {**fresh, "tries": 0, "before": old["before"] + sides}
            line = f"Thank you, I have noted your company's answer about {name.removeprefix('rule: ')}: {item['value']}."
            _tell(c, {s["by"] for s in sides} - {who}, line)
            return line
        return ""
    if not old or old["state"] != "answered":
        c["boxes"][name] = fresh
    elif name == "approver" and item["state"] == "answered":  # "my boss agreed now" always counts, whatever the AI calls it
        c["boxes"][name] = {**fresh, "before": old["before"] + [{k: old[k] for k in ("value", "quote", "by", "at")}]}
    elif item["versus"] == "adds" and item["state"] == "answered":
        if new["value"].lower() not in old["value"].lower():
            c["boxes"][name] = {**fresh, "value": f"{old['value']}; {new['value']}", "before": old["before"] + [{k: old[k] for k in ("value", "quote", "by", "at")}]}
    elif item["versus"] == "replaces" and item["state"] != "dont_know":
        was = {k: old[k] for k in ("value", "quote", "by", "at")}
        if old["by"] == who:  # one person changed their mind: the newer one counts
            c["boxes"][name] = {**fresh, "before": old["before"] + [was]}
        elif not same(old["value"], new["value"]):
            c["boxes"][name] = {"state": "disagree", "sides": [was, new], "tries": 0, "before": old["before"], "value": f"{was['value']} / {new['value']}", "at": new["at"]}
            _tell(c, [old["by"]], disagree_question(name, c["boxes"][name]))
    return ""


def disagree_question(name, box):
    a, b = box["sides"]
    return (f"We received two different answers from your company about {name.removeprefix('rule: ')}: \"{a['value']}\" and \"{b['value']}\". "
            "Could you agree on one together and tell us?")


def loose_rules(said):
    """The form filler sometimes writes a rule under its own heading: "rules": [...], "rule": [...] or "rule: refund days": "14 days".
    The answer is right, only the place is wrong, so we put it where it belongs. The quote is still checked against the letter."""
    out = []
    for key, value in said.items():
        if not key.lower().startswith("rule"):
            continue
        for r in value if isinstance(value, list) else [value]:
            r = r if isinstance(r, dict) else {"value": r, "quote": r}
            name = str(r.get("rule") or r.get("name") or r.get("box") or key).lower().removeprefix("rules").removeprefix("rule").strip(" :")
            if name:
                out.append({"state": "answered", "versus": "new", "quote": r.get("value"), **r, "box": "rule: " + name})
    return out


def _items(said, letter):
    """The form filler's answers in one list, each with the letter it must be proven from."""
    return [(item, letter) for item in (said.get("boxes") or []) + loose_rules(said)]


def _take(c, who, items, signals, quiet=False, stops=()):
    """Put the proven answers into the boxes. quiet: only a look ahead for the next part of a long letter. stops: the words our intent agents read as stop, cancel, pause or doubt."""
    from operator_agent.agents.conversation.reading import plain  # here, because reading uses chats, and chats uses this file
    lines = []
    for item, letter in items:
        name = str(item.get("box", "")).strip().lower() if isinstance(item, dict) else ""
        if isinstance(item, dict) and item.get("state") in ("new", "same", "adds", "replaces"):  # right answer, word in the wrong field
            item = {**item, "versus": item["state"], "state": "answered"}
        proven = isinstance(item, dict) and isinstance(item.get("quote"), str) and plain(item["quote"]) and plain(item["quote"]) in plain(letter)
        ok = proven and (name in BOXES or name.startswith("rule: ")) and item.get("state") in ("answered", "unclear", "dont_know") and str(item.get("value") or "").strip()
        asked = c["boxes"].get(name, {}).get("tries", 0)
        if ok and item["state"] == "dont_know" and not asked:
            ok = False  # nobody asked them, so they cannot have said "I do not know" (Beimnet's test: "what do you guys offer?")
        if ok and item["state"] != "dont_know" and (re.fullmatch(r"\W*(unknown|none|n/?a|null|not (specified|stated|mentioned|given|provided|known|clear)|unspecified|unclear)\W*", str(item["value"]), re.I) or item["quote"].strip().endswith("?")):
            ok = False  # "unknown" is not an answer, and their question to us is not one either
        if ok and name == "need" and not VAGUE.sub("", item["quote"]):
            ok = False  # "build a product for me" does not say what it should do
        if ok and name not in ("approver", "timing") and any(plain(s) in plain(item["quote"]) or plain(item["quote"]) in plain(s) for s in stops if plain(s)):
            ok = False  # "please drop our order" does not say what to build (real AI, 2026-12-26: need = "cancel the order")
        before = c["boxes"].get("approver") or {}
        waiting = before.get("state") == "answered" and not before.get("ok")  # we wait for their boss, so "Karin said yes" is the answer
        if ok and name == "approver" and not waiting and asked < 2 and not DECIDES.search(item["quote"]) and not (asked and re.match(r"\W*(no|nope|nah)\b", item["quote"], re.I)):
            ok = False  # "do it" or a plain yes does not tell us who else must agree
        if not ok:
            if not quiet:
                trace.write(who, "form answer refused", agent="form_filler", did=item, why="unknown box, not their words, or not about this box")
            continue
        lines.append(_put(c, who, {**item, "box": name, "value": str(item["value"])[:200]}))
        if name.startswith("rule: ") and item["state"] == "answered":
            signals.setdefault("facts", []).append(f"{name.removeprefix('rule: ')}: {item['value']}"[:200])
    signals["say"] = " ".join(x for x in (signals.get("say", ""), *lines) if x)


def fill(who, ids, letter, read, last, wants=None):
    """Read the letter into the form. Saved together with the letter's ids, so a crash cannot count it twice. Returns the signals.
    wants: what intent.py decided. It is acted on BEFORE the form filler is asked, so a stop never depends on that AI."""
    from operator_agent.agents.conversation.reading import parse
    from operator_agent.agents.delivery import orders
    who = who.strip().lower()
    run = _run(who, ids)
    signals = dict(apply(who, ids, wants or {}))
    c = get(who)
    if run in c["read"]:
        return c["read"][run]
    signals["asked_general"] = CHECKS["general"] in last  # we do not ask the same thing twice in a row
    found, decided = [], intent(who, ids) or {}
    stops = [f["evidence"] for r in (decided.get("first"), decided.get("second")) if r for f in r["intents"] if f["intent"] in ("stop_all_contact", "cancel_order", "pause_work", "doubt")]
    for part in package.parts(letter):  # a very long letter part by part, so nothing at the end is missed
        shown = "\n".join(f"- {n}: {b['value']}" + (" (two colleagues disagree)" if b["state"] == "disagree" else "") for n, b in c["boxes"].items() if b.get("value")) or "(empty)"
        if c["paused"]:
            shown += "\n- The work is paused, because someone in the company asked for it."
        ask = FILLER["job"].format(boxes="\n".join(f"- {n}: {b['means']}" for n, b in BOXES.items()), form=shown, last=last or "(none)", letter=part)
        try:
            for attempt in (1, 2):
                try:
                    items = _items(parse(cards.ask(FILLER, [{"role": "user", "content": ask}], who)["text"]), part)
                    break
                except (ValueError, AttributeError, TypeError):
                    if attempt == 2:
                        raise ValueError("the form filler gave no clear answer") from None
        except Exception as err:
            steps.show(who, "form filler", f"failed: {str(err)[:200]}")
            trace.write(who, "form filler failed", why=str(err)[:200])
            raise  # their stop is already acted on. The rest is not read yet, so we do not answer. The letter stays saved
        found += items
        _take(c, who, items, {}, quiet=True, stops=stops)
    with db.tx():  # the owner may have changed the record while the AI was reading: put the answers into the newest one
        c = get(who)
        was = (c["boxes"].get("budget") or {}).get("value")
        _take(c, who, found, signals, stops=stops)
        budget = c["boxes"].get("budget") or {}
        _yes_and_no(c, who, signals, read, run)
        _save(who, c)
        order, most = orders.current(who, "delivery-harness"), [float(n) for n in re.findall(r"\d+(?:\.\d+)?", str(budget.get("value") or "").replace(",", ""))]
        if order and budget.get("value") != was and most and max(most) < order["price"]:  # they can spend less than the order costs: the second place where a missed "too expensive" is caught
            orders.price_refused(who, ids, budget.get("quote") or budget["value"], max(most), only_new=True)
        new = orders.renew(who, ids)  # an order that is not built yet follows the newest answers, in the same transaction
        if new and new["changed"]:
            signals["changed"] = new
            signals["say"] = " ".join(x for x in (signals["say"], changed_line(new, c)) if x)
        c["read"][run] = signals
        _save(who, c)
    steps.show(who, "company form", "; ".join(f"{n}={b.get('value')} [{b['state']}]" for n, b in c["boxes"].items()) or "(empty)")
    trace.write(who, "form filled", agent="form_filler", did={"company": key(who), "boxes": c["boxes"], "signals": signals, "paused": c["paused"]})
    return signals


def intent(who, ids):
    """What intent.py decided for these letters, or None."""
    return get(who).get("intents", {}).get(_run(who, ids))


def save_intent(who, ids, decision):
    with db.tx():
        c = get(who)
        _join(c, who.strip().lower())
        c.setdefault("intents", {})[_run(who, ids)] = decision
        _save(who, c)


def not_understood(who):
    """Messages of this person that no decision covers yet, oldest first."""
    from operator_agent.persistence import chats
    who = who.strip().lower()
    done = {i for run in get(who).get("intents", {}) if run.startswith(who + " ") for i in run[len(who) + 1:].split("+")}
    return [m for m in chats.waiting(who) if m["id"] not in done]


def not_in_form(who):
    """Messages that we understood but did not put into the form yet. They can change what the company wants."""
    from operator_agent.persistence import chats
    if permissions.closed(who):  # we read these for the order at once (workflow.act_on_it), and they stay open for the owner
        return []
    done = {i for run in get(who)["read"] if run.startswith(who + " ") for i in run[len(who) + 1:].split("+")}
    return [m for m in chats.waiting(who) if m["id"] not in done]


def act(who, wants):
    """Hold, pause or go on, without a letter of its own."""
    who = who.strip().lower()
    with db.tx():
        c = get(who)
        _join(c, who)
        _act(c, who, dict(wants), None)
        _save(who, c)
    deliver(who)


def apply(who, ids, wants):
    """Act on what they want from us: stop, cancel, pause, doubt, go on. Once per letter, before any other AI reads it. Returns the signals for the reply."""
    who, run = who.strip().lower(), _run(who, ids)
    with db.tx():
        c = get(who)
        if run not in c.setdefault("acted", {}):
            _join(c, who)
            signals = {"say": "", **wants}
            _act(c, who, signals, run)
            c["acted"][run] = signals
            _save(who, c)
        return c["acted"][run]


def changed_line(new, c):
    """What we tell the customer about their change. Only what is true at this moment."""
    values = "; ".join(f"{n.removeprefix('rule: ')}: {c['boxes'][n]['value']}" for n in new["changed"] if n in c["boxes"])
    if new["state"] == "placed":
        return f"I have noted your change ({values}). Order {new['order']} is already at our factory with the earlier version, so I have shown your change to the owner."
    if new["state"] == "submitting":
        return f"I have noted your change ({values}). Order {new['order']} was just being handed to our factory. The owner will tell you which version it has."
    return f"I have changed order {new['order']} ({values}). It waits for our owner's approval" + (" again" if new["approved"] else "") + ", and nothing is built before that. Please tell me if I noted it wrongly."


def _bought(c, who):
    from operator_agent.agents.delivery import orders
    return bool(c["yes"] or orders.current(who, "delivery-harness"))


def _act(c, who, signals, run):
    """Pause, hold, go on. Only from decisions of the intent code, never from single words. Who may end a hold: the person who asked for it, or our owner."""
    from operator_agent.agents.delivery import orders
    others = [p for p in c["people"] if p != who]
    if signals.get("no_offers"):
        permissions.no_offers(who, True)
    if signals.get("stop_work"):
        if not c["paused"]:
            _tell(c, others, "A colleague asked us to pause the work for your company, so we have paused it. Could you agree together and tell us: go on, or stop?", run)
        _hold(c, "paused", who, {"quote": signals["stop_work"], "cancel": bool(signals.get("cancel")), "run": run})
        c["yes"] = None
        _let_go(c, "doubt", who)
        events.record("work paused", "conversation", who, quote=signals["stop_work"], cancel=bool(signals.get("cancel")))
        order = orders.current(who, "delivery-harness")
        where = orders.take_back(order, f"{who} asked us to {'cancel' if signals.get('cancel') else 'stop the work'}: \"{signals['stop_work']}\"") if order else ""
        if signals.get("cancel") and order:
            events.record("cancel requested", "conversation", who, order=order["id"], quote=signals["stop_work"], order_was=order["state"])
            inbox.add("cancel_request", f"{who} asks to cancel order {order['id']}: \"{signals['stop_work']}\"", where, who, order["id"])
    elif signals.get("doubt") and _bought(c, who):  # only after a yes
        signals["new_doubt"] = not mine(c, "doubt", who)
        _hold(c, "doubt", who, {"quote": signals["doubt"]})
        _on_hold(who, signals["doubt"])
    elif signals.get("check") in ("work", "contact") and _bought(c, who):  # maybe a stop: hold it, and ask
        _hold(c, "doubt", who, {"quote": signals["check_quote"]})
        _on_hold(who, signals["check_quote"])
    elif signals.get("not_interested") and not signals.get("price_no") and (orders.current(who, "delivery-harness") or {}).get("state") in orders.OPEN:  # "it is not for us after all" is no cancellation, but nothing may be built on it
        words = signals["not_interested"] if isinstance(signals["not_interested"], str) else "they said no to the offer"
        _hold(c, "doubt", who, {"quote": words})
        _on_hold(who, words)
    elif signals.get("go_on") or signals.get("order_yes"):
        if _let_go(c, "doubt", who):  # only the person who had the doubt can end it
            signals["say"] = "Thank you. Your order is no longer on hold." if not c.get("doubt") else "Thank you, I have noted that. A colleague still has a doubt, so the order stays on hold."
    if signals.get("go_on") and c["paused"] and not signals.get("stop_work"):
        if not _let_go(c, "paused", who):
            signals["not_yours"] = True
            _tell(c, [p["by"] for p in _asked(c, "paused")], "A colleague of yours would like us to go on with the work. You asked us to stop, so we wait for you. Should we go on?", run)
            events.record("resume refused", "conversation", who, why="another person asked for the pause", quote=signals["go_on"])
        elif c["paused"]:
            signals["say"] = "Thank you, I have noted that. A colleague also asked us to pause, so the work stays paused until they tell us to go on."
        else:
            signals["resumed"] = True
            signals["say"] = "Thank you. The work for your company is no longer paused."
            _tell(c, others, "Your company told us to go on, so the work is no longer paused.", run)
            events.record("work resumed", "conversation", who, quote=signals["go_on"])
    if signals.get("price_no"):
        c["yes"] = None  # a yes from before was for a price they do not accept any more
    if signals.get("not_interested"):
        c["yes"], c["declined"] = None, time.time()
    elif signals.get("order_yes") or signals.get("go_on"):
        c.pop("declined", None)


def _on_hold(who, quote):
    """A doubt, or words that may mean stop. An approval from before does not count any more."""
    from operator_agent.agents.delivery import orders
    order = orders.current(who, "delivery-harness")
    if order:
        orders.take_back(order, f"{who} may not want it any more: \"{quote}\"")
        events.record("order on hold", "conversation", who, order=order["id"], quote=quote)


def _yes_and_no(c, who, signals, read, run):
    """The readers found "build it" and "do not build it" in one letter: that is a question, not a pause. We hold everything and ask."""
    pair = next((p for p in (read or {}).get("unclear", []) if {p[0]["topic"], p[1]["topic"]} == {"order_yes", "order_no"}), None)
    if not pair:
        return
    was = mine(c, "paused", who)
    if was and was.get("run") == run:
        _let_go(c, "paused", who)
        for m in c["letters"]:
            if m.get("run") == run:
                m["off"] = True
    if _bought(c, who) or (was and was.get("run") == run):
        signals["new_doubt"] = not mine(c, "doubt", who)
        _hold(c, "doubt", who, {"quote": next(f["quote"] for f in pair if f["topic"] == "order_no")})
        signals.pop("stop_work", None)


def owner_resumes(who, note=""):
    """Our owner may end every pause and doubt of a company, for example after a phone call. It is written down as the owner's decision, not as the customer's."""
    with db.tx():
        c = get(who)
        if not (c["paused"] or c.get("doubt")):
            raise ValueError("nothing is on hold here")
        c["paused"] = c["doubt"] = None
        _save(who, c)
        for i in inbox.open_items("cancel_request"):
            if i["company"] == key(who):
                inbox.close(i["id"], "the owner lets the work go on")
        events.record("work resumed", "owner", who, note=note or None)


def mark_qualified(who):
    with db.tx():
        c = get(who)
        c["qualified"] = time.time()
        _save(who, c)
        events.record("customer qualified", "conversation", who, company=key(who))


def cancel_asked(who):
    return any(p.get("cancel") for p in _asked(get(who), "paused"))


def cancel_done(who):
    c = get(who)
    c["paused"] = c["doubt"] = c["yes"] = None
    _save(who, c)


def open_points(person):
    """What the customer has not answered yet, and we would have to ask before their order can start."""
    c, out = get(person), []
    boss = c["boxes"].get("approver") or {}
    if boss.get("state") != "answered" or not boss.get("ok"):
        out.append("does anyone else have to agree?")
    out += [f"which answer about {n} counts?" for n, b in c["boxes"].items() if b["state"] == "disagree"]
    out += ["should the work go on? They asked us to stop"] * bool(c["paused"]) + ["do they still want it? They have a doubt"] * bool(c.get("doubt"))
    return out


def _maybe_colleague(person):
    """Someone at the same domain stopped, doubts or ordered, and nobody has said yet if they belong together. If they do, it counts for this order too, so we wait for the owner."""
    from operator_agent.agents.delivery import orders
    for n in customers.neighbours(person):
        c = get(n)
        if c["paused"] or c.get("doubt") or orders.current(n, "delivery-harness"):
            return n
    return None


def blocked(person, deciding=False, wish_only=False):
    """Why no order may go out for this company now, or ''. deciding: the owner is about to click yes, or the order is about to go to the factory.
    wish_only: only what the customers themselves said, not what will solve itself (a message being read, an item on the owner page)."""
    c = get(person)
    if c["paused"]:
        return "; ".join(f"{p['by']} asked us to {'cancel' if p.get('cancel') else 'pause'}: \"{p['quote']}\"" for p in _asked(c, "paused"))
    if c.get("doubt"):
        return "; ".join(f"{d['by']} said yes, but now has doubts: \"{d['quote']}\"" for d in _asked(c, "doubt"))
    held = [] if wish_only else inbox.holding(person)
    other = _maybe_colleague(person) if deciding and not wish_only else None  # the customer can still order. It is the owner who answers this first
    if other:
        return f"{other} uses the same email domain and also has an order, a stop or a doubt. First answer if they are one company"
    if held:
        return f"a message from {held[0]['customer']} needs you first: {held[0]['why']}"
    if deciding and not wish_only:
        new = [p["email"] for p in customers.colleagues(person) if not_understood(p["email"]) or not_in_form(p["email"])]
        if new:
            return f"a new message from {new[0]} is not read yet"
    boss = c["boxes"].get("approver") or {}
    if deciding and boss.get("state") == "answered" and not boss.get("ok"):
        return f"someone there still has to agree: \"{boss['quote']}\""
    split = [n for n, b in c["boxes"].items() if b["state"] == "disagree"]
    return f"two colleagues gave different answers about {', '.join(split)}" if split else ""


def qualified(person, needs):
    """Do we know everything the goal asks for? needs: box names from registry/owner/goal.yaml."""
    boxes = get(person)["boxes"]
    return all(boxes.get(n, {}).get("state") == "answered" for n in needs)


CHECKS = {"work": "I want to be sure I understand you: would you like us to go on, wait, or stop?",
          "go_on": "I want to be sure I understand you: should we go on with the work now?",
          "buy": "I want to be sure I understand you: would you like to order the pilot now?",
          "general": "I am not sure I understood you. Could you tell me in other words what you would like me to do?"}


def plan(who, signals, read, price=None):
    """What our code adds to the reply: one question at most, our own sentence about the next step, and what stops an order."""
    from operator_agent.agents.delivery import orders
    who, c = who.strip().lower(), get(who)
    boxes, order = c["boxes"], orders.current(who, "delivery-harness")
    out = {"say": signals.get("say", ""), "box": None, "question": "", "fixed": True, "hold": blocked(who), "step": None, "pending": None, "yes": signals.get("order_yes"), "facts": signals.get("facts") or []}
    unclear = (read or {}).get("unclear") or []
    out["no_contact"] = False  # intent.py decided that we may answer
    split = next((n for n, b in boxes.items() if b["state"] == "disagree"), None)
    if (price or {}).get("say"):
        out["say"], out["step"] = " ".join(x for x in (out["say"], price["say"]) if x), ""
    if c["paused"]:
        own = mine(c, "paused", who)
        out["step"] = ("I have paused the work for your company." if own else "The work for your company is paused, because a colleague asked us to pause it.") + (
            f" Order {order['id']} is already at the factory. I cannot cancel it myself, so I have shown this to the owner." if order and order["state"] == "placed" else
            f" Order {order['id']} was just being handed to our factory. We stop it if we still can, and the owner will tell you what happened." if order and order["state"] == "submitting" else " Nothing new will start.")
        if own and own.get("cancel") and order and order["state"] == "waiting":
            out["step"] = f"I have paused order {order['id']}, so nothing will start. I cannot cancel it myself, so I have shown this to the owner."
        if signals.get("not_yours"):
            out["step"] += " Only the colleague who asked for this, or our owner, can start it again. I have asked your colleague."
        out["question"] = CHECKS["go_on"] if signals.get("check") == "go_on" else "If you want to go on later, just tell me." if own else "" if signals.get("not_yours") else "Could you agree together and tell us: go on, or stop?"
    elif order and orders.price_open(order):
        asked = requests.last(who)
        out["say"] = ""  # "it waits for our owner's approval" would not be true now
        out["step"] = f"Order {order['id']} is on hold until we agree on the price. Nothing is built before that." + (" I have asked our owner about the price." if asked and asked["state"] == "waiting" else "")
        out["question"] = (price or {}).get("ask") or ""
    elif c.get("doubt"):
        if mine(c, "doubt", who):
            out["step"] = (f"Order {order['id']} is already at the factory. I cannot cancel it myself, so I have shown your words to the owner." if order and order["state"] == "placed"
                           else "Your order is on hold. Nothing starts until you tell us to go on.")
            if signals.get("check"):
                out["question"] = CHECKS.get(signals["check"], CHECKS["work"])
            elif signals.get("new_doubt"):
                out["question"] = "What makes you unsure, and would you like to go on, wait, or stop?"
    elif signals.get("check") in ("work", "go_on", "buy"):
        out.update(question=CHECKS[signals["check"]], hold="we are not sure what they want", step="")
    elif signals.get("check") == "general" and not signals.get("asked_general"):
        out.update(question=CHECKS["general"], hold="we are not sure what they want")
    elif signals.get("no_offers"):
        out["step"] = "I have noted that you do not want offers from us. I will only write about your own questions and your order."
    elif unclear:
        a, b = unclear[0]
        out.update(box="letter", question=f"You wrote \"{a['quote']}\" and also \"{b['quote']}\". Which one should we follow?", hold="the letter says two things", fixed=False, step="",
                   means=f"which of these two counts: \"{a['quote']}\" or \"{b['quote']}\"")
    elif split and boxes[split]["tries"] < FORM["max_tries"]:
        out.update(box=split, question=disagree_question(split, boxes[split]), step="")
    elif order and order["customer"] == who and order["state"] == "waiting" and boxes.get("approver", {}).get("state") == "answered" and not boxes["approver"].get("ok"):
        out["step"] = "Your order is on hold until everyone who must agree has said yes."  # the owner cannot approve it now, so we say so
        if boxes["approver"]["tries"] < FORM["max_tries"]:
            out.update(box="approver", question="Has everyone who needs to agree now said yes?")
    elif order and order["customer"] == who and order["state"] == "waiting" and any(n in BOXES and boxes[n]["state"] == "unclear" for n in (signals.get("changed") or {}).get("changed", []) if n in boxes):
        n = next(n for n in signals["changed"]["changed"] if boxes.get(n, {}).get("state") == "unclear" and n in BOXES)
        out.update(box=n, question=BOXES[n]["question"])  # their change was not clear
    elif order and order["customer"] != who and signals.get("order_yes"):  # a colleague already ordered
        out.update(box="need", question=SAME_APP)
    elif not order and not signals.get("not_interested") and (c["yes"] or not permissions.no_offers(who)):  # our questions are part of selling
        half = next((n for n, b in boxes.items() if b["state"] == "unclear" and b["tries"] < FORM["max_tries"]), None)
        turn = sorted((b["ask"], n) for n, b in BOXES.items() if isinstance(b["ask"], int))
        empty = half or next((n for _, n in turn if boxes.get(n, {"state": "asked"})["state"] == "asked" and boxes.get(n, {"tries": 0})["tries"] < FORM["max_tries"]), None)
        if empty:
            means = BOXES.get(empty, {}).get("means") or empty.removeprefix("rule: ")
            out.update(box=empty, question=BOXES.get(empty, {}).get("question") or f"Could you tell me once more how it works with {means}?", fixed=False, means=means)
        boss = boxes.get("approver", {})
        if c["yes"] and c["yes"]["by"] == who and not (boss.get("state") == "answered" and not boss.get("ok")):
            out["pending"] = c["yes"]["wants"]
    known = [f"- {n.removeprefix('rule: ')}: {b['value']}" for n, b in boxes.items() if b["state"] == "answered"]
    text = ["(What this company told us so far. It proves nothing about a price, an approval or an order.)", *known] if known else []
    if out["question"] and not out["fixed"]:
        text.append(f"Our system adds one question at the end of your reply. Write it as one last line, short and friendly: QUESTION: <ask {out['means']}>. Ask no other question.")
    elif out["question"]:
        text.append("Our system adds the question at the end of your reply. Ask no question yourself.")
    out["notes"] = "\n".join(text)
    return out


def take_question(text, plan):
    """The AI's wording, if it is only a question. A price, an approval or a promise inside it: use our own words instead."""
    from operator_agent.agents.conversation import checker
    found = re.search(r"(?mi)^\W*QUESTION:\W*(.+?)\s*$", text)
    text = re.sub(r"(?mi)^\W*QUESTION:.*$", "", text).strip()
    if not plan.get("question"):
        return text, ""
    q = found.group(1).strip() if found else ""
    fine = q.endswith("?") and len(q) < 300 and len(re.findall(r"[.!?](?=\s|$)", q)) == 1 and not checker.PRICE.search(q) and not checker.OWNER.search(q)
    return text, q if fine and not plan["fixed"] else plan["question"]


def may_order(who, wants, price, plan, step, question):
    """The customer said yes. Returns (order or None, our next-step sentence, the question)."""
    from operator_agent.agents.delivery import orders
    c, first = get(who), orders.current(who, "delivery-harness")
    if first and first["customer"] != who.strip().lower() and not plan["hold"]:
        plan["box"] = "need"
        return None, step, SAME_APP
    if first and first["customer"] == who.strip().lower():
        have = f"Your order is {first['id']}, at {first['price']} USD. " + orders.status(first)
        return None, have if step is None else step, question  # a second yes needs no new question
    if plan["hold"]:
        trace.write(who, "order held", why=plan["hold"])
        return None, step, question
    if not plan["yes"] and not plan["pending"]:  # two AIs must see the yes, and one must show their words
        trace.write(who, "order held", why="the writer saw a yes, the form filler did not")
        return None, step, question
    need, mark = c["boxes"].get("need") or {}, c["boxes"].get("approver") or {}
    no_need = need.get("state") != "answered" and need.get("tries", 0) < FORM["max_tries"]
    if not no_need and (mark.get("ok") or (mark.get("state") != "answered" and mark.get("tries", 0) >= FORM["max_tries"])):
        return wants, step, ""  # asked twice without a clear answer: our owner still decides, and sees that it is open
    c["yes"] = {"by": who.strip().lower(), "wants": wants, "price": price, "at": time.time()}
    _save(who, c)
    trace.write(who, "order held", why="we do not know yet if someone else must agree")
    if mark.get("state") == "answered":
        return None, "I keep your yes. As soon as everyone who must agree has said yes, tell me, and I will pass your order to the owner.", ""
    plan["box"] = box = "need" if no_need else "approver"  # first what to build, then who must agree
    return None, "", BOXES[box]["again" if (need if no_need else mark).get("tries") else "question"]


def sent(who, plan, out):
    """The reply is out: count the question, forget a used yes, and write to the colleagues."""
    with db.tx():
        c = get(who)
        if out["order"]:
            c["yes"] = None
        if out.get("question") and plan.get("box") not in (None, "letter") and not out["stop"]:
            b = c["boxes"].setdefault(plan["box"], {"state": "asked", "tries": 0, "before": []})
            b["tries"] += 1
        _save(who, c)
    deliver(who)


def deliver(who=None):
    """Letters to colleagues, for one company or for all. Each has an id, so it is added only once. Someone who said stop gets nothing."""
    from operator_agent.agents.conversation import salesperson
    from operator_agent.persistence import chats
    from operator_agent.policies import approvals
    sign = yaml.safe_load(approvals.list_card(salesperson.CARD.read_text()))["sign_emails_as"]
    for c in [get(who)] if who else _all().values():
        for m in c["letters"]:
            if m.get("off"):
                continue
            chats.add(m["to"], {"id": m["id"], "from": "sales", "text": f"Hello,\n\n{m['text']}\n\n{sign}"})


def split_answers(who):
    return [n for n, b in get(who)["boxes"].items() if b["state"] == "disagree"]


def needs(who):
    """What the company wants us to build, as an order must say it. If one of these changes, it is not the same order any more. Budget and "who must agree" are not part of it."""
    return {n: b["value"] + (" (not clear yet)" if b["state"] == "unclear" else "") for n, b in get(who)["boxes"].items() if b["state"] in ("answered", "unclear") and n not in ("budget", "approver")}


def answers(who):
    boss = get(who)["boxes"].get("approver") or {}
    return ["(they did not say if anyone else must agree)"] * (boss.get("state") != "answered") + [f"{n.removeprefix('rule: ')}: {b['value']}" for n, b in get(who)["boxes"].items() if b["state"] == "answered" and n != "budget"]


def table():
    """For the owner page: what we know, from whom."""
    out = []
    for name, c in _all().items():
        rows = []
        for n, b in {**{n: None for n in BOXES}, **c["boxes"]}.items():
            state = "not asked" if not b else "open: no answer" if b["state"] == "asked" and b["tries"] >= FORM["max_tries"] else b["state"].replace("dont_know", "they do not know")
            sides = (b or {}).get("sides") or ([b] if b and b.get("by") else [])
            rows.append([n, (b or {}).get("value") or "", state, ", ".join(s["by"] for s in sides), " / ".join(s["quote"] for s in sides)])
        out.append({"company": name, "people": c["people"], "blocked": blocked(c["people"][0]) if c["people"] else "", "can_resume": bool(c["paused"] or c.get("doubt")), "rows": rows})
    return out
