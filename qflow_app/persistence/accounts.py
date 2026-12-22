from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Dict, List

from .database import Database


class AccountRecords(Database):
    def list_admin_members(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT m.id, m.name, m.role, m.status, m.created_at, m.project_scope, m.permissions, m.invite_code,
                       m.user_id, u.username, u.display_name, u.email, u.phone
                FROM admin_member m
                LEFT JOIN app_user u ON u.id = m.user_id
                ORDER BY m.id DESC
                """
            ).fetchall()
        return [
            {
                "id": row[0],
                "name": row[1],
                "role": row[2],
                "status": row[3],
                "created_at": row[4],
                "project_scope": row[5] or "QuantumFlow Core",
                "permissions": json.loads(row[6] or "{}"),
                "invite_code": row[7] or "",
                "user_id": row[8],
                "username": row[9] or "",
                "display_name": row[10] or row[1],
                "email": row[11] or "",
                "phone": row[12] or "",
            }
            for row in rows
        ]

    def add_admin_member(
        self,
        name: str,
        user_id: int | None = None,
        role: str = "Developer",
        status: str = "active",
        project_scope: str = "QuantumFlow Core",
        permissions: Dict[str, Any] | None = None,
        invite_code: str = "",
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        permission_text = json.dumps(permissions or {}, ensure_ascii=False)
        with self._connect() as conn:
            if user_id is not None:
                existing = conn.execute(
                    "SELECT id FROM admin_member WHERE user_id = ? LIMIT 1", (user_id,)
                ).fetchone()
                if not existing:
                    existing = conn.execute(
                        "SELECT id FROM admin_member WHERE user_id IS NULL AND name = ? LIMIT 1",
                        (name,),
                    ).fetchone()
                if existing:
                    conn.execute(
                        """
                        UPDATE admin_member
                        SET name = ?, role = ?, status = ?, project_scope = ?, permissions = ?, invite_code = ?, user_id = ?
                        WHERE id = ?
                        """,
                        (
                            name,
                            role,
                            status,
                            project_scope,
                            permission_text,
                            invite_code,
                            user_id,
                            existing[0],
                        ),
                    )
                    row_id = existing[0]
                    return next(
                        (item for item in self.list_admin_members() if item["id"] == row_id), None
                    ) or {
                        "id": row_id,
                        "name": name,
                        "user_id": user_id,
                        "role": role,
                        "status": status,
                        "created_at": created_at,
                        "project_scope": project_scope,
                        "permissions": permissions or {},
                        "invite_code": invite_code,
                    }
            cursor = conn.execute(
                """
                INSERT INTO admin_member(name, role, status, created_at, project_scope, permissions, invite_code, user_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (name, role, status, created_at, project_scope, permission_text, invite_code, user_id),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "name": name,
            "user_id": user_id,
            "role": role,
            "status": status,
            "created_at": created_at,
            "project_scope": project_scope,
            "permissions": permissions or {},
            "invite_code": invite_code,
        }

    def delete_admin_member(self, member_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM admin_member WHERE id = ?", (member_id,))
            return cursor.rowcount > 0

    def update_admin_member(
        self,
        member_id: int,
        role: str | None = None,
        status: str | None = None,
        project_scope: str | None = None,
        permissions: Dict[str, Any] | None = None,
        invite_code: str | None = None,
    ) -> Dict[str, Any] | None:
        current = None
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, name, role, status, created_at, project_scope, permissions, invite_code, user_id
                FROM admin_member WHERE id = ?
                """,
                (member_id,),
            ).fetchone()
            if row:
                current = {
                    "role": row[2],
                    "status": row[3],
                    "project_scope": row[5] or "QuantumFlow Core",
                    "permissions": json.loads(row[6] or "{}"),
                    "invite_code": row[7] or "",
                    "user_id": row[8],
                }
            if not current:
                return None
            next_permissions = permissions if permissions is not None else current["permissions"]
            conn.execute(
                """
                UPDATE admin_member
                SET role = ?, status = ?, project_scope = ?, permissions = ?, invite_code = ?
                WHERE id = ?
                """,
                (
                    role or current["role"],
                    status or current["status"],
                    project_scope or current["project_scope"],
                    json.dumps(next_permissions, ensure_ascii=False),
                    invite_code if invite_code is not None else current["invite_code"],
                    member_id,
                ),
            )
        return next((item for item in self.list_admin_members() if item["id"] == member_id), None)

    def list_api_registry(self) -> List[Dict[str, Any]]:
        self.seed_api_registry()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, method, path, description, status, created_at
                FROM api_registry
                ORDER BY id DESC
                """
            ).fetchall()
        return [
            {
                "id": row[0],
                "method": row[1],
                "path": row[2],
                "description": row[3] or "",
                "status": row[4],
                "created_at": row[5],
            }
            for row in rows
        ]

    def add_api_registry(
        self, method: str, path: str, description: str = "", status: str = "active"
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        method = method.upper()
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT OR REPLACE INTO api_registry(method, path, description, status, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (method, path, description, status, created_at),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "method": method,
            "path": path,
            "description": description,
            "status": status,
            "created_at": created_at,
        }

    def delete_api_registry(self, api_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM api_registry WHERE id = ?", (api_id,))
            return cursor.rowcount > 0

    def seed_api_registry(self) -> None:
        defaults = [
            ("POST", "/api/tasks", "创建任务并进入调度队列"),
            ("POST", "/api/issues/:id/execute", "选择 Issue 执行"),
            ("POST", "/api/issues/:id/reject", "驳回 Issue"),
            ("GET", "/api/task-logs", "读取 Agent 执行日志"),
            ("POST", "/api/bot/chat", "飞书 Bot 对话入口"),
        ]
        created_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            for method, path, description in defaults:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO api_registry(method, path, description, status, created_at)
                    VALUES (?, ?, ?, 'active', ?)
                    """,
                    (method, path, description, created_at),
                )

    def reserve_code(self, target, channel, purpose, requester):
        now = datetime.now()
        def since(seconds):
            return (now - timedelta(seconds=seconds)).isoformat(timespec="seconds")

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            counts = conn.execute(
                """SELECT count(*), sum(target=?), sum(target=? AND created_at>?), sum(requester=?)
                   FROM verification_code WHERE created_at>? AND requester IS NOT NULL""",
                (target, target, since(60), requester, since(3600)),
            ).fetchone()
            if any((n or 0) >= limit for n, limit in zip(counts, (100, 5, 1, 20))):
                return None
            return conn.execute(
                """INSERT INTO verification_code(target,channel,purpose,code_hash,expires_at,created_at,requester)
                   VALUES(?,?,?,'',?,?,?)""", (target, channel, purpose, since(-300), since(0), requester)
            ).lastrowid

    def activate_code(self, row_id, digest):
        with self._connect() as conn:
            conn.execute("UPDATE verification_code SET code_hash=? WHERE id=? AND code_hash=''", (digest, row_id))

    def consume_code(self, target, purpose, code, verify):
        now = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            # Exclude legacy development codes and failed sends. Never fall back to a used code.
            row = conn.execute(
                """SELECT id,code_hash,attempts,used_at,expires_at FROM verification_code
                   WHERE target=? AND purpose=? AND requester IS NOT NULL AND code_hash!=''
                   ORDER BY id DESC LIMIT 1""", (target, purpose)
            ).fetchone()
            if not row or row[2] >= 5 or row[3] or row[4] <= now:
                return False
            accepted = verify(code, row[1])
            conn.execute("UPDATE verification_code SET attempts=attempts+1, used_at=? WHERE id=?",
                         (now if accepted else None, row[0]))
            return accepted

    def user_for_contact(self, target):
        column = "email" if "@" in target else "phone"
        with self._connect() as conn:
            row = conn.execute(f"SELECT id FROM app_user WHERE {column}=?", (target,)).fetchone()
        return self.get_user(row[0]) if row else None

    def google_user(self, subject: str):
        import secrets
        # Never link by a user-editable name or a local (test-verified) email.
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("CREATE TABLE IF NOT EXISTS google_identity (subject TEXT PRIMARY KEY, "
                         "user_id INTEGER UNIQUE NOT NULL REFERENCES app_user(id) ON DELETE CASCADE)")
            row = conn.execute("SELECT user_id FROM google_identity WHERE subject=?", (subject,)).fetchone()
            if row:
                uid = row[0]
            else:
                name = "google_" + secrets.token_hex(8)
                uid = conn.execute(
                    "INSERT INTO app_user(username,display_name,password_hash,created_at) VALUES(?,?,?,?)",
                    (name, "Google · " + name[-6:], "!", datetime.now().isoformat(timespec="seconds"))
                ).lastrowid
                conn.execute("INSERT INTO google_identity VALUES(?,?)", (subject, uid))
        return self.get_user(uid)

    def create_user(
        self,
        username: str,
        display_name: str,
        password_hash: str,
        email: str | None = None,
        phone: str | None = None,
        role: str = "Developer",
        status: str = "active",
    ) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO app_user(username, display_name, email, phone, password_hash, role, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (username, display_name, email, phone, password_hash, role, status, created_at),
            )
            row_id = cursor.lastrowid
        return {
            "id": row_id,
            "username": username,
            "display_name": display_name,
            "email": email,
            "phone": phone,
            "role": role,
            "status": status,
            "created_at": created_at,
            "last_login_at": None,
        }

    def find_user_by_account(self, account: str) -> Dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, username, display_name, email, phone, password_hash, role, status, created_at, last_login_at
                FROM app_user
                WHERE username = ? OR email = ? OR phone = ? OR display_name = ?
                LIMIT 1
                """,
                (account, account, account, account),
            ).fetchone()
        return self._user_from_row(row, include_password=True) if row else None

    def get_user(self, user_id: int) -> Dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, username, display_name, email, phone, password_hash, role, status, created_at, last_login_at
                FROM app_user
                WHERE id = ?
                """,
                (user_id,),
            ).fetchone()
        return self._user_from_row(row) if row else None

    def update_user_password(self, user_id: int, password_hash: str) -> Dict[str, Any] | None:
        with self._connect() as conn:
            conn.execute("UPDATE app_user SET password_hash = ? WHERE id = ?", (password_hash, user_id))
        return self.get_user(user_id)

    def update_user_profile(
        self, user_id: int, username: str, email: str = "", phone: str = ""
    ) -> Dict[str, Any] | None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE app_user SET username = ?, email = ?, phone = ? WHERE id = ?",
                (username, email or None, phone or None, user_id),
            )
        return self.get_user(user_id)

    def update_user_access(
        self, user_id: int, role: str | None = None, status: str | None = None
    ) -> Dict[str, Any] | None:
        current = self.get_user(user_id)
        if not current:
            return None
        with self._connect() as conn:
            conn.execute(
                "UPDATE app_user SET role = ?, status = ? WHERE id = ?",
                (role or current["role"], status or current["status"], user_id),
            )
        return self.get_user(user_id)

    def touch_user_login(self, user_id: int) -> None:
        last_login_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute("UPDATE app_user SET last_login_at = ? WHERE id = ?", (last_login_at, user_id))

    def create_session(self, token: str, user_id: int, expires_at: str) -> Dict[str, Any]:
        created_at = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO user_session(token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (token, user_id, created_at, expires_at),
            )
        return {"token": token, "user_id": user_id, "created_at": created_at, "expires_at": expires_at}

    def get_session_user(self, token: str, now: str) -> Dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.id, u.username, u.display_name, u.email, u.phone, u.password_hash,
                       u.role, u.status, u.created_at, u.last_login_at
                FROM user_session s
                JOIN app_user u ON u.id = s.user_id
                WHERE s.token = ? AND s.expires_at > ? AND u.status = 'active'
                """,
                (token, now),
            ).fetchone()
        return self._user_from_row(row) if row else None

    def delete_session(self, token: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM user_session WHERE token = ?", (token,))
            return cursor.rowcount > 0

    def _user_from_row(self, row: tuple[Any, ...], include_password: bool = False) -> Dict[str, Any]:
        user = {
            "id": row[0],
            "username": row[1],
            "display_name": row[2],
            "email": row[3],
            "phone": row[4],
            "role": row[6],
            "status": row[7],
            "created_at": row[8],
            "last_login_at": row[9],
        }
        if include_password:
            user["password_hash"] = row[5]
        return user
