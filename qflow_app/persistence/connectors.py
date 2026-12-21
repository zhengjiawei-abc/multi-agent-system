from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List

from .database import Database


class ConnectorRecords(Database):
    def enqueue_connector_message(
        self,
        connector: str,
        event_type: str,
        payload: Dict[str, Any],
        conversation_id: str | None = None,
        recipient_id: str | None = None,
        status: str = "pending",
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        payload_text = json.dumps(payload, ensure_ascii=False)
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO connector_outbox(
                    connector, conversation_id, recipient_id, event_type,
                    payload, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (connector, conversation_id, recipient_id, event_type, payload_text, status, created_at),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "connector": connector,
            "conversation_id": conversation_id,
            "recipient_id": recipient_id,
            "event_type": event_type,
            "payload": payload,
            "status": status,
            "created_at": created_at,
            "sent_at": None,
        }

    def recent_outbox(self, limit: int = 50, status: str | None = None) -> List[Dict[str, Any]]:
        query = """
            SELECT id, connector, conversation_id, recipient_id, event_type,
                   payload, status, created_at, sent_at, result, attempt_count, next_attempt_at
            FROM connector_outbox
        """
        params: tuple[Any, ...]
        if status:
            query += " WHERE status = ?"
            params = (status, limit)
        else:
            params = (limit,)
        query += " ORDER BY id DESC LIMIT ?"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            {
                "id": row[0],
                "connector": row[1],
                "conversation_id": row[2],
                "recipient_id": row[3],
                "event_type": row[4],
                "payload": json.loads(row[5]),
                "status": row[6],
                "created_at": row[7],
                "sent_at": row[8],
                "result": json.loads(row[9]) if row[9] else {},
                "attempt_count": row[10],
                "next_attempt_at": row[11],
            }
            for row in rows
        ]

    def mark_outbox_sent(
        self, message_id: int, status: str = "sent", result: Dict[str, Any] | None = None
    ) -> Dict[str, Any] | None:
        sent_at = datetime.now().isoformat(timespec="seconds") if status in {"sent", "dry_run"} else None
        result_text = json.dumps(result or {}, ensure_ascii=False)
        with self._connect() as conn:
            attempt_count = conn.execute(
                "SELECT attempt_count FROM connector_outbox WHERE id = ?", (message_id,)
            ).fetchone()
            attempts = int(attempt_count[0]) + 1 if attempt_count else 1
            next_attempt_at = None
            if status == "failed":
                delay_seconds = min(60, 2 ** min(attempts, 5))
                next_attempt_at = datetime.fromtimestamp(
                    datetime.now().timestamp() + delay_seconds
                ).isoformat(timespec="seconds")
            conn.execute(
                "UPDATE connector_outbox SET status = ?, sent_at = ?, result = ?, attempt_count = ?, next_attempt_at = ? WHERE id = ?",
                (status, sent_at, result_text, attempts, next_attempt_at, message_id),
            )
            row = conn.execute(
                """
                SELECT id, connector, conversation_id, recipient_id, event_type,
                       payload, status, created_at, sent_at, result, attempt_count, next_attempt_at
                FROM connector_outbox
                WHERE id = ?
                """,
                (message_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "connector": row[1],
            "conversation_id": row[2],
            "recipient_id": row[3],
            "event_type": row[4],
            "payload": json.loads(row[5]),
            "status": row[6],
            "created_at": row[7],
            "sent_at": row[8],
            "result": json.loads(row[9]) if row[9] else {},
            "attempt_count": row[10],
            "next_attempt_at": row[11],
        }

    def retryable_outbox(self, limit: int = 20) -> List[Dict[str, Any]]:
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, connector, conversation_id, recipient_id, event_type,
                       payload, status, created_at, sent_at, result, attempt_count, next_attempt_at
                FROM connector_outbox
                WHERE status = 'pending'
                   OR (status = 'failed' AND (next_attempt_at IS NULL OR next_attempt_at <= ?))
                ORDER BY id ASC
                LIMIT ?
                """,
                (now, limit),
            ).fetchall()
        return [
            {
                "id": row[0],
                "connector": row[1],
                "conversation_id": row[2],
                "recipient_id": row[3],
                "event_type": row[4],
                "payload": json.loads(row[5]),
                "status": row[6],
                "created_at": row[7],
                "sent_at": row[8],
                "result": json.loads(row[9]) if row[9] else {},
                "attempt_count": row[10],
                "next_attempt_at": row[11],
            }
            for row in rows
        ]

    def record_bot_message(
        self,
        connector: str,
        direction: str,
        text: str,
        conversation_id: str | None = None,
        sender_id: str | None = None,
        command: str | None = None,
        status: str = "received",
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO bot_message(
                    connector, conversation_id, sender_id, direction,
                    text, command, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (connector, conversation_id, sender_id, direction, text, command, status, created_at),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "connector": connector,
            "conversation_id": conversation_id,
            "sender_id": sender_id,
            "direction": direction,
            "text": text,
            "command": command,
            "status": status,
            "created_at": created_at,
        }

    def recent_bot_messages(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, connector, conversation_id, sender_id, direction,
                       text, command, status, created_at
                FROM bot_message
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "id": row[0],
                "connector": row[1],
                "conversation_id": row[2],
                "sender_id": row[3],
                "direction": row[4],
                "text": row[5],
                "command": row[6],
                "status": row[7],
                "created_at": row[8],
            }
            for row in rows
        ]
