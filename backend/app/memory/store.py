from __future__ import annotations

import json
import re
import sqlite3
import uuid
from pathlib import Path
from threading import RLock
from typing import List, Optional, Set

from ..config import DB_PATH
from ..models import ChatMessage, MemoryItem, utc_now_iso


def _extract_tokens(text: str) -> Set[str]:
    """Tokenize mixed Chinese/English text into words and Chinese bigrams for lightweight recall."""
    clean = text.strip().lower()
    if not clean:
        return set()
    tokens: Set[str] = set()
    for word in re.findall(r"[a-z0-9_]+", clean):
        if len(word) >= 2:
            tokens.add(word)
    zh_chars = re.findall(r"[\u4e00-\u9fff]+", clean)
    for seg in zh_chars:
        if len(seg) == 1:
            tokens.add(seg)
        else:
            for i in range(len(seg) - 1):
                tokens.add(seg[i : i + 2])
    return tokens


class MemoryStore:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'text',
                    related_task_id TEXT
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL DEFAULT 'fact',
                    content TEXT NOT NULL,
                    tags TEXT NOT NULL DEFAULT '[]',
                    importance INTEGER NOT NULL DEFAULT 3,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )

    # --- Chat History ---
    def add_message(
        self,
        role: str,
        content: str,
        source: str = "text",
        related_task_id: Optional[str] = None,
    ) -> ChatMessage:
        msg = ChatMessage(
            id=f"msg-{uuid.uuid4().hex[:10]}",
            role=role,
            content=content,
            timestamp=utc_now_iso(),
            source=source,
            related_task_id=related_task_id,
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (id, role, content, timestamp, source, related_task_id) VALUES (?, ?, ?, ?, ?, ?)",
                (msg.id, msg.role, msg.content, msg.timestamp, msg.source, msg.related_task_id),
            )
        return msg

    def list_messages(self, limit: int = 50) -> List[ChatMessage]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, role, content, timestamp, source, related_task_id FROM messages ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            ).fetchall()
        items = [
            ChatMessage(
                id=r["id"],
                role=r["role"],
                content=r["content"],
                timestamp=r["timestamp"],
                source=r["source"],
                related_task_id=r["related_task_id"],
            )
            for r in reversed(rows)
        ]
        return items

    def clear_messages(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM messages")

    # --- Long-Term Memories ---
    def add_memory(
        self,
        content: str,
        category: str = "fact",
        tags: Optional[List[str]] = None,
        importance: int = 3,
    ) -> MemoryItem:
        now = utc_now_iso()
        item = MemoryItem(
            id=f"mem-{uuid.uuid4().hex[:10]}",
            category=category,
            content=content.strip(),
            tags=tags or [],
            importance=max(1, min(5, int(importance))),
            created_at=now,
            updated_at=now,
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO memories (id, category, content, tags, importance, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    item.id,
                    item.category,
                    item.content,
                    json.dumps(item.tags, ensure_ascii=False),
                    item.importance,
                    item.created_at,
                    item.updated_at,
                ),
            )
        return item

    def list_memories(self, limit: int = 100) -> List[MemoryItem]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, category, content, tags, importance, created_at, updated_at FROM memories ORDER BY importance DESC, updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._row_to_memory(r) for r in rows]

    def delete_memory(self, memory_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            return cur.rowcount > 0

    def recall(self, query: str, limit: int = 6) -> List[MemoryItem]:
        all_items = self.list_memories(limit=300)
        if not all_items:
            return []
        q_tokens = _extract_tokens(query)
        if not q_tokens:
            return all_items[:limit]

        scored = []
        for idx, item in enumerate(all_items):
            haystack = f"{item.content} {' '.join(item.tags)} {item.category}"
            item_tokens = _extract_tokens(haystack)
            overlap = len(q_tokens & item_tokens)
            recency_bonus = max(0.0, 1.0 - idx / max(1, len(all_items)))
            score = overlap * 3.0 + item.importance * 0.6 + recency_bonus * 0.5
            scored.append((score, overlap, item))

        scored.sort(key=lambda x: (x[1] > 0, x[0]), reverse=True)
        return [x[2] for x in scored[:limit]]

    @staticmethod
    def _row_to_memory(r: sqlite3.Row) -> MemoryItem:
        try:
            tags = json.loads(r["tags"]) if r["tags"] else []
        except Exception:
            tags = []
        return MemoryItem(
            id=r["id"],
            category=r["category"],
            content=r["content"],
            tags=tags,
            importance=r["importance"],
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
