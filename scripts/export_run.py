"""Export the run records from var/business.db (not in git) into traces/, read-only.

python scripts/export_run.py  ->  traces/events_<day>.jsonl and traces/run_summary_<day>.json
Every figure in RESULTS.md comes from run_summary_<day>.json or traces/trace.jsonl.
"""
import collections
import datetime
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DAY = sys.argv[1] if len(sys.argv) > 1 else "2026-12-26"
c = sqlite3.connect(f"file:{ROOT / 'var' / 'business.db'}?mode=ro", uri=True)
c.row_factory = sqlite3.Row
q = lambda s, *a: [dict(r) for r in c.execute(s, a)]
utc = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if t else None

with open(ROOT / "traces" / f"events_{DAY}.jsonl", "w", encoding="utf-8", newline="\n") as f:
    for e in q("SELECT * FROM events ORDER BY n"):
        e["at"] = utc(e["at"])
        e["data"] = json.loads(e["data"])
        f.write(json.dumps(e, ensure_ascii=False) + "\n")

runs = collections.Counter()
for r in q("SELECT email FROM customers"):
    m = re.search(r"-([0-9a-f]{8})\.market$", r["email"])
    runs[m.group(1) if m else "local tests"] += 1

ai = collections.defaultdict(lambda: {"calls": 0, "tokens_in": 0, "tokens_out": 0, "models": collections.Counter()})
for line in open(ROOT / "traces" / "trace.jsonl", encoding="utf-8"):
    try:
        d = json.loads(line)
    except ValueError:
        continue
    if d.get("step") == "ai call":
        a = ai[d.get("agent") or d.get("card") or "?"]
        a["calls"] += 1
        a["tokens_in"] += d.get("tokens_in") or 0
        a["tokens_out"] += d.get("tokens_out") or 0
        a["models"][d.get("model")] += 1

summary = {
    "source": "var/business.db (read-only) and traces/trace.jsonl",
    "events_first": utc(q("SELECT min(at) a FROM events")[0]["a"]),
    "events_last": utc(q("SELECT max(at) a FROM events")[0]["a"]),
    "customers_by_market_session": dict(runs),
    "events_by_kind": {r["k"]: r["n"] for r in q("SELECT coalesce(name, kind) k, count(*) n FROM events GROUP BY k ORDER BY n DESC")},
    "market_mail_recipients": q("SELECT count(DISTINCT customer_id) n FROM events WHERE kind='market mail sent'")[0]["n"],
    "contact_state": {r["contact"]: r["n"] for r in q("SELECT contact, count(*) n FROM permissions GROUP BY contact")},
    "contact_rules": {r["kind"]: r["n"] for r in q("SELECT kind, count(*) n FROM contact_rules GROUP BY kind")},
    "owner_items": [r for r in q("SELECT kind, state, count(*) n FROM inbox GROUP BY kind, state")],
    "orders": q("SELECT id, customer_id, price, state, factory_state FROM orders"),
    "tasks": q("SELECT agent, status, count(*) n FROM tasks GROUP BY agent, status"),
    "injected_instructions": [e["data"] for e in q("SELECT data FROM events WHERE coalesce(name, kind)='asked to skip a rule'") for e["data"] in [json.loads(e["data"])]],
    "memory_rows": q("SELECT count(*) n FROM memory")[0]["n"],
    "ai_calls_by_agent": {k: {**v, "models": dict(v["models"])} for k, v in ai.items()},
}
(ROOT / "traces" / f"run_summary_{DAY}.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
print(json.dumps({k: summary[k] for k in ("events_first", "events_last", "market_mail_recipients", "contact_state", "memory_rows")}))
