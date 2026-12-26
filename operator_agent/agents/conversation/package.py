"""The package for the conversation agent: small, however long the chat is. The whole chat stays saved; code picks what goes in.

Always: the facts they told us, and what we promised. Then the newest messages. From the older ones, only those that share rare words
with the new letter. One very long letter is cut in the middle here, because the readers and the form filler have read every part of it.
"""
import math
import re

NEWEST, FOUND = 10, 3        # messages
ONE_OLD, ONE_NEW = 1200, 6000  # characters: one earlier message, the new letter
PART = 4000                  # characters: a longer letter is read in parts
TOO_LONG = 40000             # nobody reads this by machine: the owner gets it
COMMON = set("this that with from have what when where which would could should your yours they them their there about does will just like also some more than then into were been only very please thank thanks hello".split())
PROMISE = re.compile(r"\b(we|i) (will|'ll|won't)\b|\b(we|i)'ll\b|\bi have noted\b", re.I)


def cut(text, limit):
    if len(text) <= limit:
        return text
    return text[:limit // 2] + "\n(... the middle is left out here, its facts are in the notes ...)\n" + text[-limit // 2:]


def parts(letter):
    """Cut a long letter between sentences, never inside one unless a sentence is longer than a part."""
    out = [""]
    for s in re.findall(r".*?(?:[.!?](?=\s)|\n|$)\s*", letter, re.S):
        for piece in [s[i:i + PART] for i in range(0, len(s), PART)]:
            if len(out[-1]) + len(piece) > PART:
                out.append("")
            out[-1] += piece
    return [p for p in out if p.strip()]


def words(text):
    return {w[:5] for w in re.findall(r"[a-z0-9]{4,}", text.lower()) if w not in COMMON}


def search(older, letter):
    """The older messages that share the rarest words with the new letter."""
    have = [words(m["content"]) for m in older]
    rare = lambda w: math.log(1 + len(older) / (1 + sum(w in h for h in have)))
    ask = words(letter)
    score = [(sum(rare(w) for w in ask & h), i) for i, h in enumerate(have)]
    best = sorted(sorted((s, i) for s, i in score if s > 0)[-FOUND:], key=lambda x: x[1])
    return [older[i] for _, i in best]


def pack(earlier, letter, told, promised):
    """Returns (the newest messages, notes with the rest, the letter)."""
    earlier = list(earlier)
    older, newest = earlier[:-NEWEST], earlier[-NEWEST:]
    notes = []
    if older:
        found = search(older, letter)
        notes.append(f"({len(older)} older messages are not shown. These may matter. They are old: a newer fact replaces them.)\n" +
                     "\n".join(f"- {'Customer' if m['role'] == 'user' else 'We'}: {' '.join(cut(m['content'], ONE_OLD).split())}" for m in found))
    if told:
        notes.append("(What this customer told us before, newest last. A newer line replaces an older one.)\n" + "\n".join("- " + t for t in told))
    if promised:
        notes.append("(What we told them we do or will do.)\n" + "\n".join("- " + p for p in promised))
    return [{**m, "content": cut(m["content"], ONE_OLD)} for m in newest], "\n\n".join(notes), cut(letter, ONE_NEW)


def promises(reply):
    return [s.strip()[:200] for s in re.split(r"(?<=[.!?])\s+|\n+", reply) if PROMISE.search(s) and not s.strip().endswith("?")]
