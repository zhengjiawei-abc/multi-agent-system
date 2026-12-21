from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

from .database import Database


class CommunityRecords(Database):
    def record_collaboration_comment(
        self,
        author: str,
        text: str,
        kind: str = "suggestion",
        target_key: str | None = None,
        votes: int = 0,
        status: str = "open",
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO collaboration_comment(
                    author, text, kind, target_key, votes, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (author, text, kind, target_key, votes, status, created_at),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "author": author,
            "name": author,
            "text": text,
            "kind": kind,
            "target_key": target_key,
            "votes": votes,
            "status": status,
            "created_at": created_at,
        }

    def recent_collaboration_comments(self, limit: int = 80, kind: str | None = None) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if kind:
                rows = conn.execute(
                    """
                    SELECT id, author, text, kind, target_key, votes, status, created_at
                    FROM collaboration_comment
                    WHERE kind = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (kind, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, author, text, kind, target_key, votes, status, created_at
                    FROM collaboration_comment
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [
            {
                "id": row[0],
                "author": row[1],
                "name": row[1],
                "text": row[2],
                "kind": row[3],
                "target_key": row[4],
                "votes": row[5],
                "status": row[6],
                "created_at": row[7],
            }
            for row in reversed(rows)
        ]

    def clear_collaboration_comments(self, kind: str | None = None) -> int:
        with self._connect() as conn:
            if kind:
                cursor = conn.execute("DELETE FROM collaboration_comment WHERE kind = ?", (kind,))
            else:
                cursor = conn.execute("DELETE FROM collaboration_comment")
            return cursor.rowcount

    def record_codex_memory(
        self,
        source: str,
        role: str,
        text: str,
        tags: str = "",
        pinned: bool = False,
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            existing = None
            if pinned or "project-index" in tags:
                existing = conn.execute(
                    "SELECT id FROM codex_memory WHERE source = ? AND role = ? AND tags = ? LIMIT 1",
                    (source, role, tags),
                ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE codex_memory
                    SET text = ?, pinned = ?, created_at = ?
                    WHERE id = ?
                    """,
                    (text, 1 if pinned else 0, created_at, existing[0]),
                )
                row_id = existing[0]
            else:
                cursor = conn.execute(
                    """
                    INSERT INTO codex_memory(source, role, text, tags, pinned, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (source, role, text, tags, 1 if pinned else 0, created_at),
                )
                row_id = cursor.lastrowid
        return {
            "id": row_id,
            "source": source,
            "role": role,
            "text": text,
            "tags": tags,
            "pinned": bool(pinned),
            "created_at": created_at,
        }

    def recent_codex_memories(self, limit: int = 80) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, source, role, text, tags, pinned, created_at
                FROM codex_memory
                ORDER BY pinned DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            {
                "id": row[0],
                "source": row[1],
                "role": row[2],
                "text": row[3],
                "tags": row[4],
                "pinned": bool(row[5]),
                "created_at": row[6],
            }
            for row in rows
        ]

    def create_project_room(
        self, name: str, description: str, owner: str, invite_code: str
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO project_room(name, description, owner, invite_code, status, created_at)
                VALUES (?, ?, ?, ?, 'active', ?)
                """,
                (name, description, owner, invite_code, created_at),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "name": name,
            "description": description,
            "owner": owner,
            "invite_code": invite_code,
            "status": "active",
            "created_at": created_at,
            "member_count": 0,
        }

    def list_project_rooms(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT r.id, r.name, r.description, r.owner, r.invite_code, r.status, r.created_at,
                       COUNT(m.id) AS member_count
                FROM project_room r
                LEFT JOIN project_room_member m ON m.room_id = r.id AND m.status = 'active'
                GROUP BY r.id
                ORDER BY r.id DESC
                """
            ).fetchall()
        return [
            {
                "id": row[0],
                "name": row[1],
                "description": row[2] or "",
                "owner": row[3] or "",
                "invite_code": row[4],
                "status": row[5],
                "created_at": row[6],
                "member_count": row[7],
            }
            for row in rows
        ]

    def find_project_room_by_invite(self, invite_code: str) -> Dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, name, description, owner, invite_code, status, created_at
                FROM project_room
                WHERE invite_code = ? AND status = 'active'
                """,
                (invite_code,),
            ).fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "name": row[1],
            "description": row[2] or "",
            "owner": row[3] or "",
            "invite_code": row[4],
            "status": row[5],
            "created_at": row[6],
        }

    def join_project_room(
        self,
        room_id: int,
        user_id: int | None,
        display_name: str,
        role: str = "Developer",
    ) -> Dict[str, Any]:
        joined_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO project_room_member(room_id, user_id, display_name, role, status, joined_at)
                VALUES (?, ?, ?, ?, 'active', ?)
                """,
                (room_id, user_id, display_name, role, joined_at),
            )
            row = conn.execute(
                """
                SELECT id, room_id, user_id, display_name, role, status, joined_at
                FROM project_room_member
                WHERE room_id = ? AND (user_id = ? OR display_name = ?)
                ORDER BY id DESC LIMIT 1
                """,
                (room_id, user_id, display_name),
            ).fetchone()
        return {
            "id": row[0],
            "room_id": row[1],
            "user_id": row[2],
            "display_name": row[3],
            "role": row[4],
            "status": row[5],
            "joined_at": row[6],
        }

    def list_user_project_rooms(self, user_id: int) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT r.id, r.name, r.description, r.owner, r.invite_code, r.status,
                       m.role, m.joined_at
                FROM project_room_member m
                JOIN project_room r ON r.id = m.room_id
                WHERE m.user_id = ? AND m.status = 'active'
                ORDER BY m.id DESC
                """,
                (user_id,),
            ).fetchall()
        return [
            {
                "id": row[0],
                "name": row[1],
                "description": row[2] or "",
                "owner": row[3] or "",
                "invite_code": row[4],
                "status": row[5],
                "role": row[6],
                "joined_at": row[7],
            }
            for row in rows
        ]

    def get_project_room(self, room_id: int) -> Dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, name, description, owner, invite_code, status, created_at
                FROM project_room
                WHERE id = ?
                """,
                (room_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "name": row[1],
            "description": row[2] or "",
            "owner": row[3] or "",
            "invite_code": row[4],
            "status": row[5],
            "created_at": row[6],
        }

    def record_project_room_message(
        self,
        room_id: int,
        author: str,
        text: str,
        user_id: int | None = None,
        kind: str = "chat",
        file_name: str | None = None,
        code_language: str | None = None,
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO project_room_message(room_id, user_id, author, kind, text, file_name, code_language, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (room_id, user_id, author, kind, text, file_name, code_language, created_at),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "room_id": room_id,
            "user_id": user_id,
            "author": author,
            "kind": kind,
            "text": text,
            "file_name": file_name,
            "code_language": code_language,
            "created_at": created_at,
        }

    def list_project_room_messages(self, room_id: int, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, room_id, user_id, author, kind, text, file_name, code_language, created_at
                FROM project_room_message
                WHERE room_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (room_id, limit),
            ).fetchall()
        return [
            {
                "id": row[0],
                "room_id": row[1],
                "user_id": row[2],
                "author": row[3],
                "kind": row[4],
                "text": row[5],
                "file_name": row[6],
                "code_language": row[7],
                "created_at": row[8],
            }
            for row in reversed(rows)
        ]
