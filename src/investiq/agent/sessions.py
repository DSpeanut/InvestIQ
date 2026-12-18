"""Saved chat sessions: one row per thread, the whole ThreadMemory as JSON. SQLite, local, git-ignored (data/agent/)."""
from __future__ import annotations

import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from investiq.agent.memory import ThreadMemory
from investiq.core.config import ROOT

DEFAULT_PATH = ROOT / "data" / "agent" / "sessions.db"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SessionStore:
    def __init__(self, path: Path | str = DEFAULT_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS sessions (
                thread_id TEXT PRIMARY KEY, ticker TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, memory_json TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT, trace_id TEXT NOT NULL, thread_id TEXT, value TEXT NOT NULL,
                comment TEXT, created_at TEXT NOT NULL)""")

    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return closing_commit(db)

    def create(self, ticker: str) -> ThreadMemory:
        memory = ThreadMemory(thread_id=uuid.uuid4().hex, ticker=ticker.upper())
        now = _now()
        with self._db() as db:
            db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?)", (memory.thread_id, memory.ticker, "", now, now, memory.model_dump_json()))
        return memory

    def get(self, thread_id: str) -> ThreadMemory | None:
        with self._db() as db:
            row = db.execute("SELECT memory_json FROM sessions WHERE thread_id=?", (thread_id,)).fetchone()
        return ThreadMemory.model_validate_json(row["memory_json"]) if row else None

    def save(self, memory: ThreadMemory) -> None:
        with self._db() as db:
            db.execute("UPDATE sessions SET ticker=?, title=?, updated_at=?, memory_json=? WHERE thread_id=?",
                       (memory.ticker, memory.title, _now(), memory.model_dump_json(), memory.thread_id))

    def list(self, ticker: str | None = None, limit: int = 50) -> list[dict]:
        sql = "SELECT thread_id, ticker, title, created_at, updated_at, json_array_length(json_extract(memory_json, '$.turns')) AS turns FROM sessions"
        args: tuple = ()
        if ticker:
            sql, args = sql + " WHERE ticker=?", (ticker.upper(),)
        with self._db() as db:
            return [dict(r) for r in db.execute(sql + " ORDER BY updated_at DESC LIMIT ?", (*args, limit)).fetchall()]

    def rename(self, thread_id: str, title: str) -> bool:
        memory = self.get(thread_id)
        if memory is None:
            return False
        memory.title = title.strip()[:120]
        self.save(memory)
        return True

    def delete(self, thread_id: str) -> bool:
        with self._db() as db:
            return db.execute("DELETE FROM sessions WHERE thread_id=?", (thread_id,)).rowcount > 0

    def add_feedback(self, trace_id: str, value: str, thread_id: str | None = None, comment: str | None = None) -> None:
        with self._db() as db:
            db.execute("INSERT INTO feedback (trace_id, thread_id, value, comment, created_at) VALUES (?,?,?,?,?)",
                       (trace_id, thread_id, value, comment, _now()))

    def feedback(self, thread_id: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM feedback", ()
        if thread_id:
            sql, args = sql + " WHERE thread_id=?", (thread_id,)
        with self._db() as db:
            return [dict(r) for r in db.execute(sql + " ORDER BY id", args).fetchall()]

    def expire(self, days: int) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        with self._db() as db:
            return db.execute("DELETE FROM sessions WHERE updated_at < ?", (cutoff,)).rowcount


class closing_commit:
    """sqlite3 connection as a context manager that commits and always closes (the stdlib one only commits)."""
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def __enter__(self) -> sqlite3.Connection:
        return self.db

    def __exit__(self, exc_type, *_):
        try:
            self.db.rollback() if exc_type else self.db.commit()
        finally:
            self.db.close()
