from __future__ import annotations

import json
import re
import sqlite3
import uuid
from pathlib import Path
from threading import RLock
from typing import List, Optional, Set

from ..config import DB_PATH
from ..models import (
    ChatMessage,
    ConversationSession,
    MemoryItem,
    ScheduleItem,
    TaskArtifact,
    WorkerStatus,
    WorkerTask,
    utc_now_iso,
)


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
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '新对话',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL DEFAULT 'default',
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

                CREATE TABLE IF NOT EXISTS token_usage (
                    id TEXT PRIMARY KEY,
                    role_type TEXT NOT NULL,
                    source_name TEXT NOT NULL DEFAULT '',
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    cost_usd REAL NOT NULL DEFAULT 0.0,
                    task_id TEXT,
                    timestamp TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS artifacts (
                    id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    task_title TEXT NOT NULL DEFAULT '',
                    adapter TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL,
                    path TEXT NOT NULL,
                    rel_path TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'other',
                    action TEXT NOT NULL DEFAULT 'created',
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS worker_tasks (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    instruction TEXT NOT NULL,
                    adapter TEXT NOT NULL,
                    workspace TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    progress_summary TEXT NOT NULL DEFAULT '',
                    result TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    logs_json TEXT NOT NULL DEFAULT '[]',
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    cost_usd REAL NOT NULL DEFAULT 0.0,
                    artifacts_json TEXT NOT NULL DEFAULT '[]'
                );

                CREATE TABLE IF NOT EXISTS schedules (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    schedule_type TEXT NOT NULL DEFAULT 'interval',
                    interval_minutes INTEGER NOT NULL DEFAULT 60,
                    daily_time TEXT NOT NULL DEFAULT '09:00',
                    action_type TEXT NOT NULL DEFAULT 'dispatch_worker',
                    adapter TEXT NOT NULL DEFAULT 'claude_code',
                    workspace TEXT NOT NULL DEFAULT '',
                    prompt TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    last_run_at TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )
            # Safe schema migration for existing DBs created before conversation_id existed
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(messages)").fetchall()]
            if "conversation_id" not in cols:
                conn.execute("ALTER TABLE messages ADD COLUMN conversation_id TEXT NOT NULL DEFAULT 'default'")

            # Ensure at least one conversation exists
            cnt = conn.execute("SELECT COUNT(*) AS c FROM conversations").fetchone()["c"]
            if cnt == 0:
                now = utc_now_iso()
                conn.execute(
                    "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    ("default", "默认对话", now, now),
                )

    # --- Conversations ---
    def ensure_conversation(self, conv_id: Optional[str] = None) -> str:
        with self._lock, self._connect() as conn:
            if conv_id:
                row = conn.execute("SELECT id FROM conversations WHERE id = ?", (conv_id,)).fetchone()
                if row:
                    return row["id"]
            row = conn.execute("SELECT id FROM conversations ORDER BY updated_at DESC LIMIT 1").fetchone()
            if row:
                return row["id"]
            now = utc_now_iso()
            new_id = f"conv-{uuid.uuid4().hex[:8]}"
            conn.execute(
                "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (new_id, "新对话", now, now),
            )
            return new_id

    def create_conversation(self, title: str = "新对话") -> ConversationSession:
        now = utc_now_iso()
        cid = f"conv-{uuid.uuid4().hex[:8]}"
        clean_title = title.strip() or "新对话"
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (cid, clean_title, now, now),
            )
        return ConversationSession(id=cid, title=clean_title, created_at=now, updated_at=now)

    def list_conversations(self, limit: int = 60) -> List[ConversationSession]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.id, c.title, c.created_at, c.updated_at,
                       COUNT(m.id) AS message_count,
                       COALESCE((
                           SELECT m2.content FROM messages m2
                           WHERE m2.conversation_id = c.id
                           ORDER BY m2.timestamp DESC LIMIT 1
                       ), '') AS last_preview
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            ConversationSession(
                id=r["id"],
                title=r["title"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
                message_count=int(r["message_count"] or 0),
                last_preview=str(r["last_preview"] or "")[:60],
            )
            for r in rows
        ]

    def rename_conversation(self, conv_id: str, title: str) -> Optional[ConversationSession]:
        clean = title.strip()
        if not clean:
            return None
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (clean, now, conv_id),
            )
            if cur.rowcount == 0:
                return None
        for c in self.list_conversations(limit=100):
            if c.id == conv_id:
                return c
        return None

    def delete_conversation(self, conv_id: str) -> bool:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
            cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
            deleted = cur.rowcount > 0
            # Keep at least one conversation available
            cnt = conn.execute("SELECT COUNT(*) AS c FROM conversations").fetchone()["c"]
            if cnt == 0:
                now = utc_now_iso()
                conn.execute(
                    "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (f"conv-{uuid.uuid4().hex[:8]}", "新对话", now, now),
                )
            return deleted

    # --- Chat History ---
    def add_message(
        self,
        role: str,
        content: str,
        source: str = "text",
        related_task_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> ChatMessage:
        cid = self.ensure_conversation(conversation_id)
        now = utc_now_iso()
        msg = ChatMessage(
            id=f"msg-{uuid.uuid4().hex[:10]}",
            conversation_id=cid,
            role=role,
            content=content,
            timestamp=now,
            source=source,
            related_task_id=related_task_id,
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (id, conversation_id, role, content, timestamp, source, related_task_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (msg.id, msg.conversation_id, msg.role, msg.content, msg.timestamp, msg.source, msg.related_task_id),
            )
            # Auto-title new conversations on first user message
            if role == "user":
                row = conn.execute("SELECT title FROM conversations WHERE id = ?", (cid,)).fetchone()
                if row and row["title"] in ("新对话", "默认对话"):
                    auto_title = content.strip().replace("\n", " ")[:20]
                    if auto_title:
                        conn.execute(
                            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                            (auto_title, now, cid),
                        )
                        return msg
            conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, cid))
        return msg

    def list_messages(self, limit: int = 50, conversation_id: Optional[str] = None) -> List[ChatMessage]:
        cid = self.ensure_conversation(conversation_id)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, conversation_id, role, content, timestamp, source, related_task_id
                FROM messages
                WHERE conversation_id = ?
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (cid, limit),
            ).fetchall()
        items = [
            ChatMessage(
                id=r["id"],
                conversation_id=r["conversation_id"],
                role=r["role"],
                content=r["content"],
                timestamp=r["timestamp"],
                source=r["source"],
                related_task_id=r["related_task_id"],
            )
            for r in reversed(rows)
        ]
        return items

    def clear_messages(self, conversation_id: Optional[str] = None) -> None:
        with self._lock, self._connect() as conn:
            if conversation_id:
                conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            else:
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

    def update_memory(
        self,
        memory_id: str,
        content: str,
        category: str = "fact",
        tags: Optional[List[str]] = None,
        importance: int = 3,
    ) -> Optional[MemoryItem]:
        now = utc_now_iso()
        clean_tags = [t.strip() for t in (tags or []) if t.strip()]
        imp = max(1, min(5, int(importance)))
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE memories
                SET category = ?, content = ?, tags = ?, importance = ?, updated_at = ?
                WHERE id = ?
                """,
                (category, content.strip(), json.dumps(clean_tags, ensure_ascii=False), imp, now, memory_id),
            )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT id, category, content, tags, importance, created_at, updated_at FROM memories WHERE id = ?",
                (memory_id,),
            ).fetchone()
        return self._row_to_memory(row) if row else None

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

    # --- Token Usage Tracking ---
    def record_usage(
        self,
        role_type: str,  # 'orchestrator' | 'worker'
        source_name: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        total_tokens: Optional[int] = None,
        cost_usd: float = 0.0,
        task_id: Optional[str] = None,
    ) -> dict:
        in_tok = max(0, int(input_tokens or 0))
        out_tok = max(0, int(output_tokens or 0))
        tot_tok = int(total_tokens) if total_tokens is not None and total_tokens > 0 else (in_tok + out_tok)
        rec = {
            "id": f"use-{uuid.uuid4().hex[:10]}",
            "role_type": role_type,
            "source_name": source_name,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "total_tokens": tot_tok,
            "cost_usd": float(cost_usd or 0.0),
            "task_id": task_id,
            "timestamp": utc_now_iso(),
        }
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO token_usage
                    (id, role_type, source_name, input_tokens, output_tokens, total_tokens, cost_usd, task_id, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec["id"],
                    rec["role_type"],
                    rec["source_name"],
                    rec["input_tokens"],
                    rec["output_tokens"],
                    rec["total_tokens"],
                    rec["cost_usd"],
                    rec["task_id"],
                    rec["timestamp"],
                ),
            )
        return rec

    def get_usage_summary(self, recent_limit: int = 20) -> dict:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT role_type,
                       COUNT(*) AS calls,
                       COALESCE(SUM(input_tokens), 0) AS input_tokens,
                       COALESCE(SUM(output_tokens), 0) AS output_tokens,
                       COALESCE(SUM(total_tokens), 0) AS total_tokens,
                       COALESCE(SUM(cost_usd), 0.0) AS cost_usd
                FROM token_usage
                GROUP BY role_type
                """
            ).fetchall()

            recent_rows = conn.execute(
                """
                SELECT id, role_type, source_name, input_tokens, output_tokens, total_tokens, cost_usd, task_id, timestamp
                FROM token_usage
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (recent_limit,),
            ).fetchall()

        summary = {
            "orchestrator": {"calls": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "cost_usd": 0.0},
            "worker": {"calls": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "cost_usd": 0.0},
        }
        for r in rows:
            rt = r["role_type"]
            if rt in summary:
                summary[rt] = {
                    "calls": int(r["calls"]),
                    "input_tokens": int(r["input_tokens"]),
                    "output_tokens": int(r["output_tokens"]),
                    "total_tokens": int(r["total_tokens"]),
                    "cost_usd": round(float(r["cost_usd"]), 6),
                }

        grand_total = summary["orchestrator"]["total_tokens"] + summary["worker"]["total_tokens"]
        return {
            **summary,
            "grand_total_tokens": grand_total,
            "recent": [dict(r) for r in recent_rows],
        }

    def clear_usage(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM token_usage")

    # --- Task Artifacts ---
    def add_artifacts(self, items: List[TaskArtifact]) -> List[TaskArtifact]:
        if not items:
            return []
        with self._lock, self._connect() as conn:
            for a in items:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO artifacts
                        (id, task_id, task_title, adapter, name, path, rel_path, kind, action, size_bytes, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        a.id,
                        a.task_id,
                        a.task_title,
                        a.adapter,
                        a.name,
                        a.path,
                        a.rel_path,
                        a.kind,
                        a.action,
                        a.size_bytes,
                        a.created_at,
                    ),
                )
        return items

    def list_artifacts(self, task_id: str = "", query: str = "", limit: int = 120) -> List[TaskArtifact]:
        sql = "SELECT id, task_id, task_title, adapter, name, path, rel_path, kind, action, size_bytes, created_at FROM artifacts"
        clauses: List[str] = []
        params: List[object] = []
        if task_id.strip():
            clauses.append("task_id = ?")
            params.append(task_id.strip())
        if query.strip():
            like = f"%{query.strip()}%"
            clauses.append("(name LIKE ? OR path LIKE ? OR task_title LIKE ? OR kind LIKE ?)")
            params.extend([like, like, like, like])
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            TaskArtifact(
                id=r["id"],
                task_id=r["task_id"],
                task_title=r["task_title"],
                adapter=r["adapter"],
                name=r["name"],
                path=r["path"],
                rel_path=r["rel_path"],
                kind=r["kind"],
                action=r["action"],
                size_bytes=int(r["size_bytes"] or 0),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def delete_artifact(self, artifact_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM artifacts WHERE id = ?", (artifact_id,))
            return cur.rowcount > 0

    # --- Worker Tasks Persistence ---
    def save_task(self, task: WorkerTask) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO worker_tasks (
                    id, title, instruction, adapter, workspace, status,
                    created_at, started_at, finished_at, progress_summary,
                    result, error, logs_json, input_tokens, output_tokens,
                    total_tokens, cost_usd, artifacts_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task.id,
                    task.title,
                    task.instruction,
                    task.adapter,
                    task.workspace,
                    task.status.value,
                    task.created_at,
                    task.started_at,
                    task.finished_at,
                    task.progress_summary,
                    task.result,
                    task.error,
                    json.dumps(task.logs[-300:], ensure_ascii=False),
                    int(task.input_tokens or 0),
                    int(task.output_tokens or 0),
                    int(task.total_tokens or 0),
                    float(task.cost_usd or 0.0),
                    json.dumps([a.model_dump() for a in task.artifacts], ensure_ascii=False),
                ),
            )

    def list_saved_tasks(self, limit: int = 100) -> List[WorkerTask]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM worker_tasks ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        tasks: List[WorkerTask] = []
        for r in rows:
            try:
                logs = json.loads(r["logs_json"]) if r["logs_json"] else []
            except Exception:
                logs = []
            try:
                raw_arts = json.loads(r["artifacts_json"]) if r["artifacts_json"] else []
                arts = [TaskArtifact.model_validate(a) for a in raw_arts]
            except Exception:
                arts = []
            try:
                st = WorkerStatus(r["status"])
            except Exception:
                st = WorkerStatus.COMPLETED
            tasks.append(
                WorkerTask(
                    id=r["id"],
                    title=r["title"],
                    instruction=r["instruction"],
                    adapter=r["adapter"],
                    workspace=r["workspace"],
                    status=st,
                    created_at=r["created_at"],
                    started_at=r["started_at"],
                    finished_at=r["finished_at"],
                    progress_summary=r["progress_summary"],
                    result=r["result"],
                    error=r["error"],
                    logs=logs,
                    input_tokens=int(r["input_tokens"] or 0),
                    output_tokens=int(r["output_tokens"] or 0),
                    total_tokens=int(r["total_tokens"] or 0),
                    cost_usd=float(r["cost_usd"] or 0.0),
                    artifacts=arts,
                )
            )
        return tasks

    def delete_saved_task(self, task_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM worker_tasks WHERE id = ?", (task_id,))
            return cur.rowcount > 0

    # --- Schedules (Cron / Interval Automation) ---
    def save_schedule(self, item: ScheduleItem) -> ScheduleItem:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO schedules (
                    id, name, schedule_type, interval_minutes, daily_time,
                    action_type, adapter, workspace, prompt, enabled, last_run_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.id,
                    item.name,
                    item.schedule_type,
                    max(1, int(item.interval_minutes or 60)),
                    item.daily_time,
                    item.action_type,
                    item.adapter,
                    item.workspace,
                    item.prompt,
                    1 if item.enabled else 0,
                    item.last_run_at,
                    item.created_at,
                ),
            )
        return item

    def list_schedules(self) -> List[ScheduleItem]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM schedules ORDER BY created_at DESC").fetchall()
        return [
            ScheduleItem(
                id=r["id"],
                name=r["name"],
                schedule_type=r["schedule_type"],
                interval_minutes=int(r["interval_minutes"]),
                daily_time=r["daily_time"],
                action_type=r["action_type"],
                adapter=r["adapter"],
                workspace=r["workspace"],
                prompt=r["prompt"],
                enabled=bool(r["enabled"]),
                last_run_at=r["last_run_at"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def get_schedule(self, schedule_id: str) -> Optional[ScheduleItem]:
        for s in self.list_schedules():
            if s.id == schedule_id:
                return s
        return None

    def delete_schedule(self, schedule_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))
            return cur.rowcount > 0
