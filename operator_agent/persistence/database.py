"""One SQLite file for the business: customers, permissions, chats, companies, orders, tasks, owner items, memory and the event history.

This is "what is true now". It is not the LangGraph checkpoint file (checkpointer.py), which only knows where an unfinished run stopped.
`with tx() as c:` makes everything inside happen together or not at all. A tx inside a tx joins the outer one.
"""
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

FILE = Path(__file__).resolve().parents[2] / "var" / "business.db"
_here = threading.local()  # one connection per thread

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT, company TEXT NOT NULL, thread_id TEXT UNIQUE NOT NULL,
  source TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS permissions (customer_id TEXT PRIMARY KEY REFERENCES customers(id), contact TEXT NOT NULL DEFAULT 'open' CHECK (contact IN ('open','checking','held','stopped')),
  no_offers INTEGER NOT NULL DEFAULT 0, why TEXT, text TEXT, message_ids TEXT NOT NULL DEFAULT '[]', set_by TEXT, at REAL);
CREATE TABLE IF NOT EXISTS contact_rules (n INTEGER PRIMARY KEY AUTOINCREMENT, customer_id TEXT NOT NULL REFERENCES customers(id), ref TEXT NOT NULL, message_ids TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('checking','paused','held','stopped')), until TEXT, text TEXT, why TEXT, set_by TEXT NOT NULL, at REAL NOT NULL, ended REAL, answer TEXT,
  UNIQUE (customer_id, ref), CHECK (kind<>'paused' OR until IS NOT NULL));
CREATE TABLE IF NOT EXISTS chats (customer_id TEXT PRIMARY KEY REFERENCES customers(id), data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS companies (key TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders (n INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, customer_id TEXT NOT NULL REFERENCES customers(id), customer TEXT NOT NULL, product TEXT NOT NULL,
  wants TEXT NOT NULL, price REAL NOT NULL, approval TEXT, state TEXT NOT NULL, asked REAL, decided REAL, attempt INTEGER NOT NULL DEFAULT 1,
  factory_state TEXT, factory_note TEXT, release TEXT, checked REAL);
CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, agent TEXT NOT NULL, customer_id TEXT, lane TEXT NOT NULL, thread_id TEXT NOT NULL,
  payload TEXT NOT NULL DEFAULT '{}', why TEXT NOT NULL DEFAULT '', done_when TEXT NOT NULL DEFAULT '', priority INTEGER NOT NULL DEFAULT 5, dedupe TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','running','completed','failed')), attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL DEFAULT 4,
  run_after REAL NOT NULL DEFAULT 0, worker TEXT, token TEXT, lease_until REAL, result TEXT, error TEXT, created_by TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending_task ON tasks(dedupe) WHERE status = 'pending';
CREATE UNIQUE INDEX IF NOT EXISTS one_running_per_lane ON tasks(lane) WHERE status = 'running';
CREATE TABLE IF NOT EXISTS inbox (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, customer_id TEXT, company TEXT, ref TEXT NOT NULL DEFAULT '', text TEXT NOT NULL, why TEXT NOT NULL,
  data TEXT NOT NULL DEFAULT '{}', holds INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'open', answer TEXT, created REAL NOT NULL, decided REAL);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_item ON inbox(kind, ifnull(customer_id, ''), ref) WHERE state = 'open';
CREATE TABLE IF NOT EXISTS memory (id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL CHECK (scope IN ('customer','company','business')), subject TEXT NOT NULL, key TEXT NOT NULL,
  value TEXT, source TEXT NOT NULL, at REAL NOT NULL, replaced_by INTEGER, forgotten REAL);
CREATE INDEX IF NOT EXISTS memory_subject ON memory(scope, subject);
CREATE TABLE IF NOT EXISTS events (n INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, kind TEXT NOT NULL, actor TEXT NOT NULL, customer_id TEXT, task_id INTEGER, data TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS events_no_change BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'the event history is never changed'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'the event history is never deleted'); END;
CREATE TABLE IF NOT EXISTS order_versions (order_id TEXT NOT NULL, version INTEGER NOT NULL, text TEXT NOT NULL, wish TEXT NOT NULL, told TEXT NOT NULL, form TEXT NOT NULL,
  message_ids TEXT NOT NULL, said_by TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY (order_id, version));
CREATE TRIGGER IF NOT EXISTS versions_no_change BEFORE UPDATE ON order_versions BEGIN SELECT RAISE(ABORT, 'a version of an order is never changed'); END;
CREATE TRIGGER IF NOT EXISTS versions_no_delete BEFORE DELETE ON order_versions BEGIN SELECT RAISE(ABORT, 'a version of an order is never deleted'); END;
CREATE TABLE IF NOT EXISTS order_prices (n INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('agreed','rejected')), price REAL, was REAL,
  quote TEXT NOT NULL, message_ids TEXT NOT NULL, said_by TEXT NOT NULL, at REAL NOT NULL);
CREATE TRIGGER IF NOT EXISTS prices_no_change BEFORE UPDATE ON order_prices BEGIN SELECT RAISE(ABORT, 'the price history is never changed'); END;
CREATE TRIGGER IF NOT EXISTS prices_no_delete BEFORE DELETE ON order_prices BEGIN SELECT RAISE(ABORT, 'the price history is never deleted'); END;
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS domains (domain TEXT PRIMARY KEY, status TEXT NOT NULL CHECK (status IN ('company','shared')), set_by TEXT NOT NULL, why TEXT NOT NULL, at REAL NOT NULL);
"""

VERSION = 4  # goes up when old files need a change. Every start brings an older file up to date once, nothing is deleted
COLUMNS = {  # added after the first version
    # approved_for: a fingerprint of the exact order the owner approved. approved_closed: approved although we may not write to them. sent_as: the number the factory confirmed.
    # version: what the customer wants now (table order_versions). approved_version: the one the owner said yes to. sent_version: the one in our last call to the factory
    # unclear: we called the factory and got no answer, so it may have the order. handing, handed_at: who is calling the factory now. blocked: why it was not sent
    "orders": {"approved_for": "TEXT", "approved_at": "REAL", "approved_closed": "INTEGER NOT NULL DEFAULT 0", "sent_as": "TEXT", "unclear": "INTEGER NOT NULL DEFAULT 0",
               "handing": "TEXT", "handed_at": "REAL", "blocked": "TEXT",
               "version": "INTEGER NOT NULL DEFAULT 1", "approved_version": "INTEGER", "sent_version": "INTEGER"},
    "order_versions": {"price": "REAL"},
    "events": {"name": "TEXT", "order_id": "TEXT"},
}


def conn():
    c = getattr(_here, "c", None)
    if c is None or _here.file != FILE:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(FILE, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA synchronous=FULL")  # "saved" must still be true after a power cut
        c.execute("PRAGMA recursive_triggers=ON")  # without it, INSERT OR REPLACE gets around the triggers that protect the history
        c.execute("PRAGMA foreign_keys=ON")
        _here.c, _here.file = c, FILE
        if not c.execute("SELECT 1 FROM sqlite_master WHERE name='settings'").fetchone() or setting("schema") != VERSION:
            c.executescript(SCHEMA)
            _up_to_date()
    return c


def _up_to_date():
    from operator_agent.persistence import old_records
    with tx():
        if setting("schema") == VERSION:  # another process was faster
            return
        for table, columns in COLUMNS.items():
            have = {r["name"] for r in rows(f"PRAGMA table_info({table})")}
            for name, kind in columns.items():
                if name not in have:
                    run(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        if setting("ready") is None:
            old_records.bring_in(FILE.parent)
            setting("ready", True)
        if (setting("schema") or 0) < 2:
            old_records.version_2()
        if (setting("schema") or 0) < 3:
            old_records.version_3()
        old_records.version_4()
        setting("schema", VERSION)


@contextmanager
def tx():
    c = conn()
    if c.in_transaction:
        yield c
        return
    c.execute("BEGIN IMMEDIATE")
    try:
        yield c
    except BaseException:
        c.execute("ROLLBACK")
        raise
    c.execute("COMMIT")


def rows(sql, *args):
    return [dict(r) for r in conn().execute(sql, args)]


def row(sql, *args):
    r = conn().execute(sql, args).fetchone()
    return dict(r) if r else None


def run(sql, *args):
    return conn().execute(sql, args)


def setting(key, value=None):
    """Read a setting, or save it if a value is given."""
    if value is None:
        r = row("SELECT value FROM settings WHERE key=?", key)
        return json.loads(r["value"]) if r else None
    run("INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", key, json.dumps(value))
    return value


def count(key, limit):
    """Count one more use of `key` today. False if today's limit is already reached."""
    with tx():
        key = f"{key}:{time.strftime('%Y-%m-%d')}"
        n = setting(key) or 0
        if n >= limit:
            return False
        setting(key, n + 1)
        return True
