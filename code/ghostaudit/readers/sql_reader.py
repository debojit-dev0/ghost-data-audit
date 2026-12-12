"""SQLite snapshot exports (inventory captures, replica sets, search primary)."""

import json
import sqlite3

from ..factory import build_fact
from ..model import Coverage
from ..util import system_of


# Evidence SQL is data from outside, so it is replayed under an authorizer that only
# allows what a snapshot export needs. ATTACH (which can create files on disk), other
# PRAGMAs, triggers, views and anything else are refused.
_ALLOWED = {
    sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_INSERT, sqlite3.SQLITE_TRANSACTION,
    sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_SAVEPOINT, sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_REINDEX,
}


def _authorizer(action, arg1, _arg2, _db, _source):
    if action in _ALLOWED:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and arg1 == "foreign_keys":
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_UPDATE and arg1 in ("sqlite_master", "sqlite_temp_master"):
        return sqlite3.SQLITE_OK        # SQLite's own bookkeeping while a CREATE TABLE runs
    return sqlite3.SQLITE_DENY


def read_sql(file, abs_path):
    facts, coverages = [], []
    db = sqlite3.connect(":memory:")
    db.set_authorizer(_authorizer)
    try:
        db.executescript(abs_path.read_text(encoding="utf-8"))
    except sqlite3.Error as exc:  # a broken export should not take the run down
        print(f"  ! could not execute {abs_path.name}: {exc}")
        return facts, coverages

    tables = [r[0] for r in db.execute("select name from sqlite_master where type='table'")]
    systems, listed = set(), set()

    if "snapshot_scope" in tables:
        systems |= {r[0] for r in db.execute("select origin_system from snapshot_scope")}

    for table in tables:
        if table == "snapshot_scope":
            continue
        cur = db.execute(f"select * from {table}")
        cols = [d[0] for d in cur.description]
        for row in cur.fetchall():
            rec = dict(zip(cols, row))
            rid = rec.get("resource_id")
            if not rid:
                continue
            if "record_json" in rec:
                body = json.loads(rec["record_json"])
                body["resource_id"] = rid
                systems.add(rec["origin_system"])
                when = file.captured_at
                record = body
            else:
                systems.add(system_of(rid))
                when = file.captured_at
                record = {k: v for k, v in rec.items() if k not in ("updated_at", "indexed_at")}
            facts.append(build_fact(file, when, rid, record, origin=table))
            listed.add(rid)

    coverages.append(Coverage(file.file_id, file.captured_at, frozenset(s for s in systems if s), frozenset(listed)))
    return facts, coverages
