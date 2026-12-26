"""Reads a long letter before the reply is written: two readers with different models, then a reviewer that sees the letter too.

Every fact needs the customer's exact words. The code throws away a fact whose words are not in the letter.
If a reader or the reviewer fails, we go on with what we have: the conversation agent always gets the whole letter as well.
"""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

from operator_agent import steps, trace
from operator_agent.agents import cards
from operator_agent.agents.conversation import package
from operator_agent.persistence import chats

LONG = 80  # words. A shorter letter goes straight to the conversation agent
READERS = [cards.load("reader_a"), cards.load("reader_b")]
REVIEWER = cards.load("letter_reviewer")


def plain(text):
    text = str(text).lower().translate(str.maketrans("’‘“”–—‑\u00a0\u202f", "''\"\"---  "))
    return " ".join(text.split()).strip(" .,;:!?\"'")


def parse(text):
    return json.loads(re.search(r"\{.*\}", text, re.S).group(0))


def proven(facts, letter, by, who):
    """Keep only facts whose quote is really in the letter."""
    good, bad = [], []
    for f in facts:
        ok = isinstance(f, dict) and all(isinstance(f.get(k), str) and f[k].strip() for k in ("topic", "fact", "quote")) and plain(f["quote"]) and plain(f["quote"]) in plain(letter)
        (good if ok else bad).append({"topic": f["topic"], "fact": f["fact"], "quote": f["quote"], "by": [by]} if ok else f)
    if bad:
        trace.write(who, "facts refused", agent=by, why="the quote is not in the letter", did=bad)
    return good


def one_reader(card, letter, who):
    try:
        out = cards.ask(card, [{"role": "user", "content": card["job"].format(letter=letter)}], who)
        return proven(parse(out["text"])["facts"], letter, card["id"], who)
    except Exception as err:
        steps.show(who, card["id"], f"failed: {str(err)[:200]}")
        trace.write(who, "reader failed", agent=card["id"], why=str(err)[:300])
        return None


def join(lists):
    """Same topic and same words from both readers = one fact, found by both."""
    out = []
    for f in [f for one in lists for f in one or []]:
        same = next((o for o in out if o["topic"] == f["topic"] and plain(o["quote"]) == plain(f["quote"])), None)
        if not same:
            out.append(dict(f))
        elif f["by"][0] not in same["by"]:
            same["by"] = same["by"] + f["by"]
    return out


def review(facts, letter, who):
    """Returns (facts, changed, unclear). The reviewer can add, and remove what only one reader found. It cannot rewrite a fact."""
    listed = "\n".join(f'{i}. [{f["topic"]}] {f["fact"]} | "{f["quote"]}" | found by {len(f["by"])} of 2' for i, f in enumerate(facts, 1)) or "(empty)"
    ask = [{"role": "user", "content": REVIEWER["job"].format(letter=letter, lists=listed, next=len(facts) + 1)}]
    try:
        said = parse(cards.ask(REVIEWER, ask, who)["text"])
    except (ValueError, AttributeError):  # the answer was cut off or is not JSON
        said = parse(cards.ask(REVIEWER, ask, who)["text"])
    # keep the numbers the reviewer used, also when one of its own facts is refused
    allf = dict(enumerate(facts, 1))
    for i, f in enumerate(said.get("missing") or [], len(facts) + 1):
        for g in proven([f], letter, REVIEWER["id"], who):
            allf[i] = g
    wrong = {int(n) for n in said.get("wrong") or [] if int(n) in allf and len(allf[int(n)]["by"]) < 2}
    if wrong:
        trace.write(who, "facts removed", agent=REVIEWER["id"], why="the reviewer says the letter does not say this", did=[allf[n] for n in sorted(wrong)])
    kept = {n: f for n, f in allf.items() if n not in wrong}
    pair = lambda a, b: (kept[int(a)], kept[int(b)]) if int(a) in kept and int(b) in kept and int(a) != int(b) else None
    changed = [p for p in (pair(c["old"], c["new"]) for c in said.get("changed") or []) if p]
    unclear = [p for p in (pair(*u) for u in said.get("unclear") or []) if p]
    return list(kept.values()), changed, unclear


def yes_and_no(facts, changed, unclear):
    """Plain code: "build it" and "do not build it" in one letter is always unclear, also when the reviewer calls it a change of mind.
    A wrong order costs more than one question. Returns (changed, unclear)."""
    order = lambda pair: {pair[0]["topic"], pair[1]["topic"]} == {"order_yes", "order_no"}
    unclear, changed = unclear + [p for p in changed if order(p)], [p for p in changed if not order(p)]
    yes, no = ([f for f in facts if f["topic"] == t] for t in ("order_yes", "order_no"))
    if yes and no and not any(order(p) for p in unclear):
        unclear = [*unclear, (yes[0], no[0])]
    return changed, unclear


def read(who, ids, letter):
    """Returns the saved reading, or None for a short letter."""
    if len(letter.split()) <= LONG:
        trace.write(who, "reading skipped", why=f"{len(letter.split())} words, the limit is {LONG}")
        return None
    done = chats.reading(who, ids)
    if done:
        return done
    facts, changed, unclear, reviewed, readers = [], [], [], True, 2
    for part in package.parts(letter):
        with ThreadPoolExecutor(2) as pool:
            lists = list(pool.map(lambda c: one_reader(c, part, who), READERS))
        some, readers = join(lists), min(readers, sum(x is not None for x in lists))
        try:
            some, ch, un = review(some, part, who)
            changed, unclear = changed + ch, unclear + un
        except Exception as err:
            reviewed = False
            steps.show(who, "letter reviewer", f"failed: {str(err)[:200]}")
            trace.write(who, "reviewer failed", agent=REVIEWER["id"], why=str(err)[:300])
        facts += some
    changed, unclear = yes_and_no(facts, changed, unclear)
    out = {"ids": list(ids), "at": time.time(), "facts": facts, "changed": changed, "unclear": unclear,
           "readers": readers, "reviewed": reviewed}
    chats.save_reading(who, out)
    steps.show(who, "readers", f"{len(facts)} facts, {len(changed)} changed, {len(unclear)} unclear, {out['readers']} of 2 readers, reviewed: {reviewed}")
    trace.write(who, "letter read", did=out)
    return out


def notes(reading):
    """What the conversation agent gets under the letter. Only the customer's side: it proves nothing about us."""
    if not reading or not reading["facts"]:
        return ""
    old = [plain(a["quote"]) for a, _ in reading["changed"]]
    text = ["(End of the letter. Notes from our readers, so that no detail is missed. They only repeat the customer and prove nothing about a price, an approval or an order.)"]
    text += [f'- {f["fact"]}' for f in reading["facts"] if plain(f["quote"]) not in old]
    text += [f'- They changed their mind. Old: "{a["quote"]}". Use this: "{b["quote"]}"' for a, b in reading["changed"]]
    if reading["unclear"]:
        text += ["These do not agree. Do not guess and do not place an order: ask the customer one short question about it."]
        text += [f'- "{a["quote"]}" / "{b["quote"]}"' for a, b in reading["unclear"]]
    return "\n".join(text)
