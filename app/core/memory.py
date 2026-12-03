"""High-level memory operations on top of :class:`app.storage.db.Database`."""

from __future__ import annotations

from typing import Any

from app.storage.db import Database


class MemoryStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # messages
    # ------------------------------------------------------------------
    def add_message(self, session_id: str, role: str, content: str, emotion: str = "") -> int:
        return self.db.add_message(session_id, role, content, emotion)

    def recent(self, session_id: str, limit: int) -> list[dict[str, Any]]:
        return self.db.recent_messages(session_id, limit)

    def all_messages(self, session_id: str, limit: int = 100) -> list[dict[str, Any]]:
        return self.db.get_messages(session_id, limit=limit)

    # ------------------------------------------------------------------
    # retrieval
    # ------------------------------------------------------------------
    def retrieve(
        self,
        session_id: str,
        query: str,
        limit: int = 3,
        exclude_ids: set[int] | None = None,
    ) -> list[dict[str, Any]]:
        if not query.strip() or limit <= 0:
            return []
        results = self.db.search_messages(session_id, query, limit=limit + 4)
        exclude_ids = exclude_ids or set()
        return [row for row in results if row["id"] not in exclude_ids][:limit]

    # ------------------------------------------------------------------
    # summaries
    # ------------------------------------------------------------------
    def latest_summary(self, session_id: str) -> dict[str, Any] | None:
        return self.db.latest_summary(session_id)

    def summary_text(self, session_id: str) -> str:
        row = self.latest_summary(session_id)
        return row["content"] if row else ""

    def save_summary(
        self,
        session_id: str,
        content: str,
        source_message_id: int,
        importance: float = 0.8,
    ) -> int:
        return self.db.add_memory(
            session_id,
            kind="summary",
            content=content,
            importance=importance,
            source_message_id=source_message_id,
        )

    def needs_summary(self, session_id: str, every: int) -> bool:
        if every <= 0:
            return False
        summary = self.latest_summary(session_id)
        last_id = int(summary["source_message_id"]) if summary else 0
        return self.db.count_messages_after(session_id, last_id) >= every

    def transcript_since(self, session_id: str, message_id: int, limit: int = 40) -> list[dict[str, Any]]:
        rows = self.db.get_messages(session_id, limit=limit)
        return [row for row in rows if row["id"] > message_id]

    def save_fact(self, session_id: str, content: str, importance: float = 0.6) -> int:
        return self.db.add_memory(session_id, "fact", content, importance)
