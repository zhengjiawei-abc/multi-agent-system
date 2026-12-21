from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

from .database import Database


class IssueRecords(Database):
    def create_issue(
        self,
        title: str,
        source: str,
        conversation_id: str | None = None,
        sender_id: str | None = None,
        task_id: str | None = None,
        external_id: str | None = None,
        status: str = "open",
    ) -> Dict[str, Any]:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO issue(
                    external_id, title, status, source, conversation_id,
                    sender_id, task_id, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (external_id, title, status, source, conversation_id, sender_id, task_id, now, now),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "external_id": external_id,
            "title": title,
            "status": status,
            "source": source,
            "conversation_id": conversation_id,
            "sender_id": sender_id,
            "task_id": task_id,
            "created_at": now,
            "updated_at": now,
        }

    def update_issue_status(self, issue_id: int, status: str) -> Dict[str, Any] | None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute("UPDATE issue SET status = ?, updated_at = ? WHERE id = ?", (status, now, issue_id))
            row = conn.execute(
                """
                SELECT id, external_id, title, status, source, conversation_id,
                       sender_id, task_id, created_at, updated_at
                FROM issue
                WHERE id = ?
                """,
                (issue_id,),
            ).fetchone()
        return self._issue_from_row(row) if row else None

    def update_issue_execution(self, issue_id: int, status: str, task_id: str) -> Dict[str, Any] | None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "UPDATE issue SET status = ?, task_id = ?, updated_at = ? WHERE id = ?",
                (status, task_id, now, issue_id),
            )
            row = conn.execute(
                """
                SELECT id, external_id, title, status, source, conversation_id,
                       sender_id, task_id, created_at, updated_at
                FROM issue
                WHERE id = ?
                """,
                (issue_id,),
            ).fetchone()
        return self._issue_from_row(row) if row else None

    def get_issue(self, issue_id: int) -> Dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, external_id, title, status, source, conversation_id,
                       sender_id, task_id, created_at, updated_at
                FROM issue
                WHERE id = ?
                """,
                (issue_id,),
            ).fetchone()
        return self._issue_from_row(row) if row else None

    def update_issue_status_by_task_id(self, task_id: str, status: str) -> Dict[str, Any] | None:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "UPDATE issue SET status = ?, updated_at = ? WHERE task_id = ?", (status, now, task_id)
            )
            row = conn.execute(
                """
                SELECT id, external_id, title, status, source, conversation_id,
                       sender_id, task_id, created_at, updated_at
                FROM issue
                WHERE task_id = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (task_id,),
            ).fetchone()
        return self._issue_from_row(row) if row else None

    def recent_issues(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, external_id, title, status, source, conversation_id,
                       sender_id, task_id, created_at, updated_at
                FROM issue
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._issue_from_row(row) for row in rows]

    def _issue_from_row(self, row: tuple[Any, ...]) -> Dict[str, Any]:
        return {
            "id": row[0],
            "external_id": row[1],
            "title": row[2],
            "status": row[3],
            "source": row[4],
            "conversation_id": row[5],
            "sender_id": row[6],
            "task_id": row[7],
            "created_at": row[8],
            "updated_at": row[9],
        }
