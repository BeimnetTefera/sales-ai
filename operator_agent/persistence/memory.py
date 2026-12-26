"""Long-term memory: useful facts we keep across conversations and restarts. Every entry has a source and a time.

Not the chat, not the order, not a checkpoint. A newer fact replaces the older one, and the older one stays visible as replaced.
forget() removes the words themselves, because a customer may ask for that.
"""
import time

from operator_agent.persistence import database as db


def remember(scope, subject, key, value, source, replace=False):
    """replace: this key holds one value. Without it, several values may live under the same key. The same value is not saved twice."""
    with db.tx():
        now = db.rows("SELECT id, value FROM memory WHERE scope=? AND subject=? AND key=? AND replaced_by IS NULL AND forgotten IS NULL", scope, subject, key)
        if any(r["value"] == value for r in now):
            return None
        new = db.run("INSERT INTO memory (scope,subject,key,value,source,at) VALUES (?,?,?,?,?,?)", scope, subject, key, value, source, time.time()).lastrowid
        if replace:
            for r in now:
                db.run("UPDATE memory SET replaced_by=? WHERE id=?", new, r["id"])
        return new


def recall(scope, subject, key=None, last=50):
    """The newest entries that still count, oldest first."""
    more, args = ("AND key=?", [key]) if key else ("", [])
    return db.rows(f"SELECT * FROM (SELECT id,key,value,source,at FROM memory WHERE scope=? AND subject=? {more} AND replaced_by IS NULL AND forgotten IS NULL ORDER BY id DESC LIMIT ?) ORDER BY id",
                   scope, subject, *args, last)


def forget(scope, subject, key=None):
    """The words are gone. That there was an entry, and when it was forgotten, stays."""
    more, args = ("AND key=?", [key]) if key else ("", [])
    return db.run(f"UPDATE memory SET value=NULL, forgotten=? WHERE scope=? AND subject=? {more} AND forgotten IS NULL", time.time(), scope, subject, *args).rowcount
