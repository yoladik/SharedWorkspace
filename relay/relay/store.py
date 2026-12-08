"""SQLite úložiště relay serveru: zprávy, debaty a úkoly."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    kind TEXT NOT NULL,
    author TEXT NOT NULL,
    author_type TEXT NOT NULL,
    text TEXT NOT NULL,
    meta TEXT NOT NULL DEFAULT '{}',
    debate_id TEXT
);
CREATE TABLE IF NOT EXISTS debates (
    id TEXT PRIMARY KEY,
    created REAL NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    debate_id TEXT,
    member TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    updated REAL NOT NULL
);
"""


class Store:
    def __init__(self, path: str):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(SCHEMA)
            self._db.commit()

    # --- zprávy -----------------------------------------------------------
    def add_message(
        self,
        kind: str,
        author: str,
        author_type: str,
        text: str,
        meta: dict[str, Any] | None = None,
        debate_id: str | None = None,
    ) -> dict[str, Any]:
        ts = time.time()
        meta_json = json.dumps(meta or {}, ensure_ascii=False)
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO messages (ts, kind, author, author_type, text, meta, debate_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (ts, kind, author, author_type, text, meta_json, debate_id),
            )
            self._db.commit()
            msg_id = cur.lastrowid
        return {
            "id": msg_id,
            "ts": ts,
            "kind": kind,
            "author": author,
            "author_type": author_type,
            "text": text,
            "meta": meta or {},
            "debate_id": debate_id,
        }

    def list_messages(self, after: int = 0, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            if after:
                rows = self._db.execute(
                    "SELECT * FROM messages WHERE id > ? ORDER BY id ASC LIMIT ?",
                    (after, limit),
                ).fetchall()
            else:
                # bez kurzoru vrať posledních `limit` zpráv
                rows = self._db.execute(
                    "SELECT * FROM (SELECT * FROM messages ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
                    (limit,),
                ).fetchall()
        return [self._msg(r) for r in rows]

    def last_message_id(self) -> int:
        with self._lock:
            row = self._db.execute("SELECT MAX(id) FROM messages").fetchone()
        return row[0] or 0

    @staticmethod
    def _msg(r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d["meta"] = json.loads(d["meta"] or "{}")
        return d

    # --- debaty -----------------------------------------------------------
    def save_debate(self, debate: dict[str, Any]) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO debates (id, created, data) VALUES (?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET data = excluded.data",
                (debate["id"], debate["created"], json.dumps(debate, ensure_ascii=False)),
            )
            self._db.commit()

    def get_debate(self, debate_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT data FROM debates WHERE id = ?", (debate_id,)).fetchone()
        return json.loads(row["data"]) if row else None

    def list_debates(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT data FROM debates ORDER BY created DESC LIMIT ?", (limit,)
            ).fetchall()
        return [json.loads(r["data"]) for r in rows]

    def debates_since(self, since_ts: float) -> int:
        with self._lock:
            row = self._db.execute(
                "SELECT COUNT(*) FROM debates WHERE created >= ?", (since_ts,)
            ).fetchone()
        return row[0]

    # --- úkoly ------------------------------------------------------------
    def add_task(self, debate_id: str | None, member: str, title: str, description: str) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO tasks (debate_id, member, title, description, status, created, updated)"
                " VALUES (?, ?, ?, ?, 'pending', ?, ?)",
                (debate_id, member, title, description, now, now),
            )
            self._db.commit()
            task_id = cur.lastrowid
        return self.get_task(task_id)  # type: ignore[return-value]

    def get_task(self, task_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row) if row else None

    def update_task(self, task_id: int, status: str, result: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            if result is None:
                self._db.execute(
                    "UPDATE tasks SET status = ?, updated = ? WHERE id = ?",
                    (status, time.time(), task_id),
                )
            else:
                self._db.execute(
                    "UPDATE tasks SET status = ?, result = ?, updated = ? WHERE id = ?",
                    (status, result, time.time(), task_id),
                )
            self._db.commit()
        return self.get_task(task_id)

    def list_tasks(
        self, member: str | None = None, status: str | None = None, debate_id: str | None = None
    ) -> list[dict[str, Any]]:
        q = "SELECT * FROM tasks WHERE 1=1"
        args: list[Any] = []
        if member:
            q += " AND member = ?"
            args.append(member)
        if status:
            q += " AND status = ?"
            args.append(status)
        if debate_id:
            q += " AND debate_id = ?"
            args.append(debate_id)
        q += " ORDER BY id ASC"
        with self._lock:
            rows = self._db.execute(q, args).fetchall()
        return [dict(r) for r in rows]
