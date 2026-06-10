"""
Persistent session memory for ai-ide-builder.
Stores interaction history, workspace file index, and tool call audit trail in SQLite.
"""

import hashlib
import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger("ai-ide-builder.memory")

DB_PATH = Path(__file__).parent / "memory.db"


class MemoryManager:
    """
    SQLite-backed memory with three tables:
      interactions  — LLM request/response pairs per session
      workspace     — indexed file metadata (path, language, last_analyzed)
      tool_calls    — MCP tool call audit trail
    """

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS interactions (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id  TEXT NOT NULL,
                    timestamp   TEXT NOT NULL,
                    request     TEXT NOT NULL,
                    response    TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS workspace (
                    file_hash   TEXT PRIMARY KEY,
                    file_path   TEXT NOT NULL,
                    language    TEXT,
                    last_analyzed TEXT,
                    summary     TEXT
                );

                CREATE TABLE IF NOT EXISTS tool_calls (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id  TEXT NOT NULL,
                    timestamp   TEXT NOT NULL,
                    tool_name   TEXT NOT NULL,
                    params      TEXT NOT NULL,
                    result      TEXT,
                    approved    INTEGER DEFAULT 0
                );

                CREATE INDEX IF NOT EXISTS idx_interactions_session
                    ON interactions(session_id);
                CREATE INDEX IF NOT EXISTS idx_tool_calls_session
                    ON tool_calls(session_id);
            """)
        logger.info("Memory DB initialized at %s", self.db_path)

    # ── Interactions ──────────────────────────────────────────────────────────

    def store_interaction(
        self,
        session_id: str,
        request: dict[str, Any],
        response: dict[str, Any],
    ):
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO interactions (session_id, timestamp, request, response) VALUES (?,?,?,?)",
                (
                    session_id,
                    datetime.utcnow().isoformat(),
                    json.dumps(request),
                    json.dumps(response),
                ),
            )

    def get_history(self, session_id: str, limit: int = 20) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT timestamp, request, response FROM interactions "
                "WHERE session_id=? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        return [
            {
                "timestamp": r["timestamp"],
                "request": json.loads(r["request"]),
                "response": json.loads(r["response"]),
            }
            for r in rows
        ]

    # ── Workspace Index ───────────────────────────────────────────────────────

    def index_file(self, file_path: str, language: str, summary: str = ""):
        file_hash = hashlib.sha256(file_path.encode()).hexdigest()
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO workspace (file_hash, file_path, language, last_analyzed, summary)
                   VALUES (?,?,?,?,?)
                   ON CONFLICT(file_hash) DO UPDATE SET
                     last_analyzed=excluded.last_analyzed,
                     summary=excluded.summary""",
                (
                    file_hash,
                    file_path,
                    language,
                    datetime.utcnow().isoformat(),
                    summary,
                ),
            )

    def get_workspace_context(self, session_id: str) -> dict[str, Any] | None:
        """Return the last 5 analyzed files as workspace context."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT file_path, language, summary FROM workspace "
                "ORDER BY last_analyzed DESC LIMIT 5"
            ).fetchall()
        if not rows:
            return None
        return {
            "recent_files": [
                {"path": r["file_path"], "language": r["language"], "summary": r["summary"]}
                for r in rows
            ]
        }

    # ── Tool Call Audit ───────────────────────────────────────────────────────

    def store_tool_call(
        self,
        session_id: str,
        tool_name: str,
        params: dict[str, Any],
        result: dict[str, Any] | None = None,
        approved: bool = False,
    ):
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO tool_calls (session_id, timestamp, tool_name, params, result, approved) "
                "VALUES (?,?,?,?,?,?)",
                (
                    session_id,
                    datetime.utcnow().isoformat(),
                    tool_name,
                    json.dumps(params),
                    json.dumps(result) if result else None,
                    1 if approved else 0,
                ),
            )

    def get_tool_call_stats(self, session_id: str) -> dict[str, Any]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT tool_name, COUNT(*) as calls, SUM(approved) as approved "
                "FROM tool_calls WHERE session_id=? GROUP BY tool_name",
                (session_id,),
            ).fetchall()
        return {r["tool_name"]: {"calls": r["calls"], "approved": r["approved"]} for r in rows}
