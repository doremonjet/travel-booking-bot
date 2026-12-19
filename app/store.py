"""Kho dữ liệu SQLite dạng tài liệu (collection / id / JSON) – đủ cho Phase 1, dễ chuyển sang Postgres sau."""
import json
import os
import sqlite3
import threading
import time

from . import config

COLLECTIONS = {"bookings", "lessons", "aliases", "zalo_sessions"}
_lock = threading.Lock()
_conn = None


def conn():
    global _conn
    if _conn is None:
        os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("""CREATE TABLE IF NOT EXISTS docs(
            col TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL, owner TEXT, updated REAL NOT NULL,
            PRIMARY KEY(col, id))""")
        _conn.execute("CREATE INDEX IF NOT EXISTS docs_col_upd ON docs(col, updated)")
        _conn.commit()
    return _conn


def reset_for_tests(path):
    global _conn
    config.DB_PATH = path
    _conn = None


def get(col, id_):
    with _lock:
        r = conn().execute("SELECT data, owner FROM docs WHERE col=? AND id=?", (col, id_)).fetchone()
    if not r:
        return None
    d = json.loads(r[0])
    d["_owner"] = r[1]
    return d


def put(col, id_, data, owner=None):
    data = {k: v for k, v in data.items() if k != "_owner"}
    with _lock:
        old = conn().execute("SELECT owner FROM docs WHERE col=? AND id=?", (col, id_)).fetchone()
        own = old[0] if old else owner
        conn().execute("INSERT OR REPLACE INTO docs(col,id,data,owner,updated) VALUES(?,?,?,?,?)",
                       (col, id_, json.dumps(data, ensure_ascii=False), own, time.time()))
        conn().commit()


def patch(col, id_, changes):
    cur = get(col, id_)
    if cur is None:
        raise KeyError(id_)
    owner = cur.pop("_owner", None)
    cur.update(changes)
    put(col, id_, cur, owner)
    return cur


def delete(col, id_):
    with _lock:
        conn().execute("DELETE FROM docs WHERE col=? AND id=?", (col, id_))
        conn().commit()


def list_docs(col, order=None, desc=True, limit=500, owner=None):
    q, args = "SELECT id, data, owner FROM docs WHERE col=?", [col]
    if owner is not None:
        q += " AND owner=?"
        args.append(owner)
    with _lock:
        rows = conn().execute(q, args).fetchall()
    out = []
    for id_, data, own in rows:
        d = json.loads(data)
        out.append({"id": id_, "data": d, "owner": own})
    if order:   # bản ghi thiếu trường sắp xếp luôn nằm cuối
        has = [x for x in out if x["data"].get(order) is not None]
        has.sort(key=lambda x: x["data"][order], reverse=desc)
        out = has + [x for x in out if x["data"].get(order) is None]
    return out[:limit]


def version(col):
    with _lock:
        r = conn().execute("SELECT COUNT(*), MAX(updated) FROM docs WHERE col=?", (col,)).fetchone()
    return f"{r[0]}-{r[1] or 0}"
