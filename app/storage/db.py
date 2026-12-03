"""SQLite persistence: sessions, messages, summaries, characters and state.

One file, no external database server.  WAL mode keeps reads fast while a turn
is being written.  FTS5 is used when available; all queries fall back to LIKE so
the app still works on a SQLite build without FTS5.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

_SCHEMA = """
CREATE TABLE IF NOT EXISTS characters (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    card_json TEXT NOT NULL,
    vrm_path TEXT DEFAULT '',
    avatar TEXT DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lorebooks (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    data_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    character_id TEXT NOT NULL,
    title TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_character ON sessions(character_id);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    emotion TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);

CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    importance REAL DEFAULT 0.5,
    source_message_id INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_memories_session ON memories(session_id, kind, id);

CREATE TABLE IF NOT EXISTS states (
    session_id TEXT PRIMARY KEY,
    affection REAL NOT NULL,
    trust REAL NOT NULL,
    valence REAL NOT NULL,
    arousal REAL NOT NULL,
    energy REAL NOT NULL,
    stage TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_seen TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    type TEXT NOT NULL,
    delta_json TEXT DEFAULT '{}',
    reason TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id, id);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

_FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    content,
    session_id UNINDEXED,
    message_id UNINDEXED,
    tokenize = 'unicode61'
);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Thin SQLite wrapper.

    A short-lived connection per operation is intentional: it avoids
    ``check_same_thread`` headaches with FastAPI/async code and keeps the
    implementation small.  For a single-user companion the overhead is trivial.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.has_fts = False
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(_SCHEMA)
            try:
                conn.executescript(_FTS_SCHEMA)
                self.has_fts = True
            except sqlite3.OperationalError:
                self.has_fts = False

    # ------------------------------------------------------------------
    # characters / lorebooks
    # ------------------------------------------------------------------
    def upsert_character(
        self,
        character_id: str,
        name: str,
        card_json: dict[str, Any] | str,
        vrm_path: str = "",
        avatar: str = "",
    ) -> None:
        payload = card_json if isinstance(card_json, str) else json.dumps(card_json, ensure_ascii=False)
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO characters(id, name, card_json, vrm_path, avatar, updated_at)
                VALUES(?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    card_json=excluded.card_json,
                    vrm_path=excluded.vrm_path,
                    avatar=excluded.avatar,
                    updated_at=excluded.updated_at
                """,
                (character_id, name, payload, vrm_path, avatar, utcnow()),
            )

    def list_characters(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM characters ORDER BY name COLLATE NOCASE").fetchall()
        return [dict(row) for row in rows]

    def get_character(self, character_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM characters WHERE id=?", (character_id,)).fetchone()
        return dict(row) if row else None

    def upsert_lorebook(self, lorebook_id: str, name: str, data: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO lorebooks(id, name, data_json, updated_at)
                VALUES(?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    data_json=excluded.data_json,
                    updated_at=excluded.updated_at
                """,
                (lorebook_id, name, json.dumps(data, ensure_ascii=False), utcnow()),
            )

    def list_lorebooks(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT id, name, updated_at FROM lorebooks ORDER BY name").fetchall()
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # sessions
    # ------------------------------------------------------------------
    def create_session(self, character_id: str, title: str = "") -> dict[str, Any]:
        session_id = uuid.uuid4().hex
        now = utcnow()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO sessions(id, character_id, title, created_at, updated_at) VALUES(?,?,?,?,?)",
                (session_id, character_id, title, now, now),
            )
        return self.get_session(session_id)  # type: ignore[return-value]

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        return dict(row) if row else None

    def list_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM sessions ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]

    def touch_session(self, session_id: str) -> None:
        with self.connect() as conn:
            conn.execute("UPDATE sessions SET updated_at=? WHERE id=?", (utcnow(), session_id))

    # ------------------------------------------------------------------
    # messages + FTS
    # ------------------------------------------------------------------
    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        emotion: str = "",
    ) -> int:
        now = utcnow()
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO messages(session_id, role, content, emotion, created_at) VALUES(?,?,?,?,?)",
                (session_id, role, content, emotion, now),
            )
            message_id = int(cur.lastrowid)
            if self.has_fts:
                try:
                    conn.execute(
                        "INSERT INTO messages_fts(content, session_id, message_id) VALUES(?,?,?)",
                        (content, session_id, message_id),
                    )
                except sqlite3.OperationalError:
                    self.has_fts = False
            conn.execute("UPDATE sessions SET updated_at=? WHERE id=?", (now, session_id))
        return message_id

    def get_messages(
        self,
        session_id: str,
        limit: int = 50,
        before_id: int | None = None,
    ) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if before_id:
                rows = conn.execute(
                    "SELECT * FROM messages WHERE session_id=? AND id<? ORDER BY id DESC LIMIT ?",
                    (session_id, before_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def recent_messages(self, session_id: str, limit: int) -> list[dict[str, Any]]:
        return self.get_messages(session_id, limit=limit)

    def count_messages_after(self, session_id: str, message_id: int) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM messages WHERE session_id=? AND id>?",
                (session_id, message_id),
            ).fetchone()
        return int(row["c"]) if row else 0

    def last_message_id(self, session_id: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT MAX(id) AS m FROM messages WHERE session_id=?", (session_id,)
            ).fetchone()
        return int(row["m"] or 0) if row else 0

    def search_messages(self, session_id: str, query: str, limit: int = 3) -> list[dict[str, Any]]:
        """Search older messages. Tries FTS5, always falls back to LIKE."""
        query = query.strip()
        if not query:
            return []
        results: list[dict[str, Any]] = []
        if self.has_fts:
            terms = re.findall(r"[\w\u4e00-\u9fff]{2,}", query)
            fts_query = " OR ".join(f'"{t}"' for t in terms[:6]) or query
            try:
                with self.connect() as conn:
                    rows = conn.execute(
                        """
                        SELECT m.* FROM messages_fts f
                        JOIN messages m ON m.id = f.message_id
                        WHERE f.session_id=? AND messages_fts MATCH ?
                        ORDER BY rank LIMIT ?
                        """,
                        (session_id, fts_query, limit),
                    ).fetchall()
                results = [dict(row) for row in rows]
            except sqlite3.OperationalError:
                results = []
        if len(results) < limit:
            with self.connect() as conn:
                rows = conn.execute(
                    """
                    SELECT * FROM messages
                    WHERE session_id=? AND content LIKE ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (session_id, f"%{query[:80]}%", limit - len(results)),
                ).fetchall()
            seen = {r["id"] for r in results}
            results.extend(dict(row) for row in rows if row["id"] not in seen)
        return results[:limit]

    # ------------------------------------------------------------------
    # memories (summary / facts)
    # ------------------------------------------------------------------
    def add_memory(
        self,
        session_id: str,
        kind: str,
        content: str,
        importance: float = 0.5,
        source_message_id: int = 0,
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO memories(session_id, kind, content, importance, source_message_id, created_at)
                VALUES(?,?,?,?,?,?)
                """,
                (session_id, kind, content, importance, source_message_id, utcnow()),
            )
            return int(cur.lastrowid)

    def get_memories(self, session_id: str, kind: str, limit: int = 5) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM memories WHERE session_id=? AND kind=? ORDER BY id DESC LIMIT ?",
                (session_id, kind, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def latest_summary(self, session_id: str) -> dict[str, Any] | None:
        memories = self.get_memories(session_id, "summary", limit=1)
        return memories[0] if memories else None

    # ------------------------------------------------------------------
    # emotion state
    # ------------------------------------------------------------------
    def get_state(self, session_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM states WHERE session_id=?", (session_id,)).fetchone()
        return dict(row) if row else None

    def save_state(self, session_id: str, state: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO states(session_id, affection, trust, valence, arousal, energy, stage, updated_at, last_seen)
                VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(session_id) DO UPDATE SET
                    affection=excluded.affection,
                    trust=excluded.trust,
                    valence=excluded.valence,
                    arousal=excluded.arousal,
                    energy=excluded.energy,
                    stage=excluded.stage,
                    updated_at=excluded.updated_at,
                    last_seen=excluded.last_seen
                """,
                (
                    session_id,
                    state["affection"],
                    state["trust"],
                    state["valence"],
                    state["arousal"],
                    state["energy"],
                    state["stage"],
                    utcnow(),
                    utcnow(),
                ),
            )

    def add_event(
        self,
        session_id: str,
        event_type: str,
        delta: dict[str, Any] | None = None,
        reason: str = "",
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO events(session_id, type, delta_json, reason, created_at) VALUES(?,?,?,?,?)",
                (
                    session_id,
                    event_type,
                    json.dumps(delta or {}, ensure_ascii=False),
                    reason,
                    utcnow(),
                ),
            )
