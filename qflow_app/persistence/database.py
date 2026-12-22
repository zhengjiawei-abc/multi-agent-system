from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._ensure_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        # WAL + busy timeout keep concurrent HTTP requests from hitting
        # "database is locked"; commit/rollback then ALWAYS close so the
        # long-running server does not leak connection handles.
        conn = sqlite3.connect(self.path, timeout=10.0)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=10000")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS team_run (
                    task_id TEXT UNIQUE NOT NULL, data TEXT NOT NULL
                )
            """)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    data TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_snapshots_created_at
                ON snapshots(created_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS adopt_record (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    reviewer_id TEXT NOT NULL,
                    option_text TEXT NOT NULL,
                    vote_weight REAL NOT NULL DEFAULT 1,
                    vote_count INTEGER NOT NULL DEFAULT 0,
                    comment TEXT,
                    target_key TEXT,
                    candidate_id TEXT,
                    adopted_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_adopt_record_adopted_at
                ON adopt_record(adopted_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS task_execution_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT,
                    agent_id TEXT NOT NULL,
                    role TEXT,
                    action TEXT NOT NULL,
                    input_text TEXT,
                    output_text TEXT,
                    duration_ms INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'ok',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_task_execution_log_created_at
                ON task_execution_log(created_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS issue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    external_id TEXT,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    source TEXT NOT NULL,
                    conversation_id TEXT,
                    sender_id TEXT,
                    task_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_issue_updated_at
                ON issue(updated_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS connector_outbox (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connector TEXT NOT NULL,
                    conversation_id TEXT,
                    recipient_id TEXT,
                    event_type TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    sent_at TEXT,
                    result TEXT,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    next_attempt_at TEXT
                )
                """
            )
            self._ensure_column(conn, "connector_outbox", "result", "TEXT")
            self._ensure_column(conn, "connector_outbox", "attempt_count", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "connector_outbox", "next_attempt_at", "TEXT")
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_connector_outbox_status
                ON connector_outbox(status, created_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bot_message (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    connector TEXT NOT NULL,
                    conversation_id TEXT,
                    sender_id TEXT,
                    direction TEXT NOT NULL,
                    text TEXT NOT NULL,
                    command TEXT,
                    status TEXT NOT NULL DEFAULT 'received',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_bot_message_created_at
                ON bot_message(created_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS code_artifact (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    target_key TEXT NOT NULL,
                    code_text TEXT NOT NULL,
                    explanation TEXT,
                    status TEXT NOT NULL DEFAULT 'generated',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_code_artifact_created_at
                ON code_artifact(created_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS project_delivery (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    package_name TEXT NOT NULL,
                    package_path TEXT NOT NULL,
                    project_path TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ready',
                    validation TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_project_delivery_task
                ON project_delivery(task_id, created_at)
                """
            )
            self._ensure_column(conn, "project_delivery", "last_test_status", "TEXT")
            self._ensure_column(conn, "project_delivery", "last_test_output", "TEXT")
            self._ensure_column(conn, "project_delivery", "last_test_at", "TEXT")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS collaboration_comment (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    author TEXT NOT NULL,
                    text TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'suggestion',
                    target_key TEXT,
                    votes INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_collaboration_comment_created_at
                ON collaboration_comment(created_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS codex_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL,
                    tags TEXT NOT NULL DEFAULT '',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_codex_memory_created_at
                ON codex_memory(created_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_member (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'Developer',
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL
                )
                """
            )
            self._ensure_column(conn, "admin_member", "project_scope", "TEXT DEFAULT 'QuantumFlow Core'")
            self._ensure_column(conn, "admin_member", "permissions", "TEXT DEFAULT '{}'")
            self._ensure_column(conn, "admin_member", "invite_code", "TEXT")
            self._ensure_column(conn, "admin_member", "user_id", "INTEGER")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS project_room (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT,
                    owner TEXT,
                    invite_code TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_project_room_invite_code
                ON project_room(invite_code)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS project_room_member (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    room_id INTEGER NOT NULL,
                    user_id INTEGER,
                    display_name TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'Developer',
                    status TEXT NOT NULL DEFAULT 'active',
                    joined_at TEXT NOT NULL,
                    UNIQUE(room_id, user_id),
                    FOREIGN KEY(room_id) REFERENCES project_room(id)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS project_room_message (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    room_id INTEGER NOT NULL,
                    user_id INTEGER,
                    author TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'chat',
                    text TEXT NOT NULL,
                    file_name TEXT,
                    code_language TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(room_id) REFERENCES project_room(id)
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_project_room_message_room
                ON project_room_message(room_id, created_at)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS api_registry (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    method TEXT NOT NULL,
                    path TEXT NOT NULL,
                    description TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_api_registry_method_path
                ON api_registry(method, path)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS app_user (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    email TEXT UNIQUE,
                    phone TEXT UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'Developer',
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    last_login_at TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_app_user_email
                ON app_user(email)
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_app_user_phone
                ON app_user(phone)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS verification_code (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    target TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    code_hash TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used_at TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_verification_code_lookup
                ON verification_code(target, purpose, created_at)
                """
            )
            self._ensure_column(conn, "verification_code", "attempts", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(conn, "verification_code", "requester", "TEXT")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_otp_created ON verification_code(created_at)")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS user_session (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES app_user(id)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS project_data_item (
                    namespace TEXT NOT NULL,
                    data_key TEXT NOT NULL,
                    value_json TEXT,
                    value_text TEXT,
                    source TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(namespace, data_key)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS project_file_snapshot (
                    path TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    content_text TEXT,
                    content_base64 TEXT,
                    stored_mode TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_project_file_snapshot_kind
                ON project_file_snapshot(kind, updated_at)
                """
            )

    def _ensure_column(self, conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
        columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        if column not in columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
