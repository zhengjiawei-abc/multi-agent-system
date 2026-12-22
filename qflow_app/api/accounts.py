from __future__ import annotations

import hashlib
from qflow_app.verification import transport
import hmac
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List

from fastapi import Body, FastAPI, Header, HTTPException, Request


def register(app: FastAPI, *, broadcast, store) -> None:
    from .google_login import google_routes

    @app.get("/api/auth/methods")
    async def auth_methods(request: Request) -> Dict[str, bool]:
        return {
            "local": True,
            "key": bool(request.client and request.client.host in {"127.0.0.1", "::1"}),
            "google": bool(os.getenv("QF_GOOGLE_CLIENT_ID") and os.getenv("QF_GOOGLE_CLIENT_SECRET")),
        }

    @app.post("/api/auth/request-code")
    @app.post("/api/auth/send-code")
    def auth_send_code(request: Request, payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        target = normalize_auth_target(str(payload.get("target") or ""))
        channel = str(payload.get("channel") or infer_auth_channel(target)).strip().lower()
        purpose = str(payload.get("purpose") or "register").strip().lower()
        if channel not in {"email", "phone"}:
            raise HTTPException(status_code=400, detail="channel must be email or phone.")
        if purpose not in {"register", "reset_password"}:
            raise HTTPException(status_code=400, detail="Unsupported verification purpose.")
        if not valid_auth_target(target, channel):
            raise HTTPException(status_code=400, detail="Invalid verification target.")
        if channel == "phone" and not re.fullmatch(r"1[3-9][0-9]{9}", target):
            raise HTTPException(400, "请输入中国大陆 11 位手机号。")
        if channel == "email" and not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+[.][A-Za-z]{2,}", target):
            raise HTTPException(400, "邮箱格式不正确。")
        send = transport(channel, purpose)
        user = store.user_for_contact(target)
        if purpose == "reset_password" and not user:
            raise HTTPException(400, "请填写账号已绑定的手机号或邮箱。")
        if purpose == "register" and user:
            raise HTTPException(409, "此联系方式已注册，请登录或找回密码。")
        requester = hash_secret(request.client.host if request.client else "local")
        row_id = store.reserve_code(target, channel, purpose, requester)
        if row_id is None:
            raise HTTPException(429, "请求过于频繁，请稍后再试。", headers={"Retry-After": "60"})
        code = str(secrets.randbelow(900000) + 100000)
        try:
            send(target, code)
        except Exception:
            raise HTTPException(502, "服务商未确认受理，请检查发送配置，稍后重试。") from None
        store.activate_code(row_id, hash_password(code))
        return {"ok": True, "channel": channel, "target": mask_auth_target(target, channel),
                "expires_in": 300, "retry_after": 60}

    @app.post("/api/auth/register")
    async def auth_register(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        username = safe_username(str(payload.get("username") or ""))
        display_name = str(payload.get("display_name") or username).strip()[:60] or username
        password = str(payload.get("password") or "")
        code = str(payload.get("code") or "").strip()
        email = normalize_auth_target(str(payload.get("email") or ""))
        phone = normalize_auth_target(str(payload.get("phone") or ""))
        if email and phone:
            raise HTTPException(400, "请只提交已验证的联系方式。")
        target = email or phone
        channel = "email" if email else "phone"
        if not username:
            raise HTTPException(status_code=400, detail="Username is required.")
        if len(password) < 6:
            raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")
        if not target:
            raise HTTPException(status_code=400, detail="Email or phone is required.")
        verify_auth_code(target, "register", code)
        try:
            user = store.create_user(
                username=username,
                display_name=display_name,
                email=email or None,
                phone=phone or None,
                password_hash=hash_password(password),
                role="Developer",
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Username, email, or phone already exists.") from exc
        token = create_user_session(int(user["id"]))
        store.touch_user_login(int(user["id"]))
        store.record_task_log(None, "auth", "Auth Service", "user_registered", username, channel)
        return {"ok": True, "token": token, "user": public_user(store.get_user(int(user["id"])) or user)}

    @app.post("/api/auth/login")
    async def auth_login(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        account = normalize_auth_target(str(payload.get("account") or ""))
        password = str(payload.get("password") or "")
        user = store.find_user_by_account(account)
        if not user or not verify_password(password, str(user.get("password_hash") or "")):
            raise HTTPException(status_code=401, detail="Invalid account or password.")
        if user.get("status") != "active":
            raise HTTPException(status_code=403, detail="User is not active.")
        token = create_user_session(int(user["id"]))
        store.touch_user_login(int(user["id"]))
        clean = public_user(store.get_user(int(user["id"])) or user)
        store.record_task_log(
            None, "auth", "Auth Service", "user_login", str(clean.get("username") or ""), "session created"
        )
        return {"ok": True, "token": token, "user": clean}

    @app.get("/api/auth/me")
    async def auth_me(authorization: str | None = Header(default=None)) -> Dict[str, Any]:
        user = current_user_from_header(authorization)
        return {"ok": True, "user": user}

    @app.post("/api/auth/logout")
    async def auth_logout(authorization: str | None = Header(default=None)) -> Dict[str, Any]:
        token = bearer_token(authorization)
        if token:
            store.delete_session(token)
        return {"ok": True}

    @app.post("/api/auth/reset-password")
    async def auth_reset_password(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        target = normalize_auth_target(str(payload.get("target") or ""))
        code = str(payload.get("code") or "").strip()
        new_password = str(payload.get("new_password") or "")
        if len(new_password) < 6:
            raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")
        verify_auth_code(target, "reset_password", code)
        user = store.user_for_contact(target)
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")
        updated = store.update_user_password(int(user["id"]), hash_password(new_password))
        store.record_task_log(None, "auth", "Auth Service", "password_reset", mask_auth_target(target, infer_auth_channel(target)), "password updated")
        return {"ok": True, "user": updated}

    @app.post("/api/auth/profile")
    async def auth_update_profile(
        payload: Dict[str, Any] = Body(...),
        authorization: str | None = Header(default=None),
    ) -> Dict[str, Any]:
        user = current_user_from_header(authorization)
        username = safe_username(str(payload.get("username") or user["username"]))
        email = normalize_optional_auth_target(str(payload.get("email") or ""))
        phone = normalize_optional_auth_target(str(payload.get("phone") or ""))
        if not username:
            raise HTTPException(status_code=400, detail="用户名不能为空。")
        if email and not valid_auth_target(email, "email"):
            raise HTTPException(status_code=400, detail="邮箱格式不正确。")
        if phone and not valid_auth_target(phone, "phone"):
            raise HTTPException(status_code=400, detail="手机号格式不正确。")
        for value, label in ((username, "用户名"), (email, "邮箱"), (phone, "手机号")):
            existing = store.find_user_by_account(value) if value else None
            if existing and int(existing.get("id") or 0) != int(user["id"]):
                raise HTTPException(status_code=409, detail=f"{label}已被其他账号绑定。")
        updated = store.update_user_profile(int(user["id"]), username, email, phone)
        return {"ok": True, "user": public_user(updated or user)}

    def normalize_auth_target(value: str) -> str:
        return value.strip().lower().replace(" ", "")

    def normalize_optional_auth_target(value: str) -> str:
        return normalize_auth_target(value) if value.strip() else ""

    def infer_auth_channel(target: str) -> str:
        return "email" if "@" in target else "phone"

    def valid_auth_target(target: str, channel: str) -> bool:
        if channel == "email":
            return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", target))
        return bool(re.match(r"^\+?\d{6,18}$", target))

    def mask_auth_target(target: str, channel: str) -> str:
        if channel == "email" and "@" in target:
            name, domain = target.split("@", 1)
            return f"{name[:2]}***@{domain}"
        if len(target) <= 7:
            return f"{target[:2]}***"
        return f"{target[:3]}****{target[-4:]}"

    def safe_username(value: str) -> str:
        cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip()).strip(".-_")
        return cleaned[:40]

    def hash_secret(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def hash_password(password: str) -> str:
        iterations = 180_000
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations
        ).hex()
        return f"pbkdf2_sha256${iterations}${salt}${digest}"

    def verify_password(password: str, stored_hash: str) -> bool:
        try:
            scheme, iterations_text, salt, expected = stored_hash.split("$", 3)
            if scheme != "pbkdf2_sha256":
                return False
            digest = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                salt.encode("utf-8"),
                int(iterations_text),
            ).hex()
            return hmac.compare_digest(digest, expected)
        except (ValueError, TypeError):
            return False

    def verify_auth_code(target: str, purpose: str, code: str) -> None:
        if not re.fullmatch("[0-9]{6}", code) or not store.consume_code(target, purpose, code, verify_password):
            raise HTTPException(400, "验证码错误、过期或已使用，请重新获取。")

    def create_user_session(user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        expires_at = (datetime.now() + timedelta(days=14)).isoformat(timespec="seconds")
        store.create_session(token, user_id, expires_at)
        return token

    def bearer_token(authorization: str | None) -> str:
        if not authorization:
            return ""
        prefix = "Bearer "
        return (
            authorization[len(prefix) :].strip()
            if authorization.startswith(prefix)
            else authorization.strip()
        )

    def current_user_from_header(authorization: str | None) -> Dict[str, Any]:
        token = bearer_token(authorization)
        if not token:
            raise HTTPException(status_code=401, detail="Missing auth token.")
        user = store.get_session_user(token, datetime.now().isoformat(timespec="seconds"))
        if not user:
            raise HTTPException(status_code=401, detail="Invalid or expired auth token.")
        return public_user(user)

    def public_user(user: Dict[str, Any]) -> Dict[str, Any]:
        clean = {key: value for key, value in user.items() if key != "password_hash"}
        return apply_founder_identity(clean)

    def is_founder_user(user: Dict[str, Any] | None) -> bool:
        if not user:
            return False
        role = str(user.get("role") or "").strip().lower()
        return bool(user.get("founder")) or role == "founder"

    def apply_founder_identity(user: Dict[str, Any] | None) -> Dict[str, Any]:
        if not user:
            return {}
        clean = dict(user)
        if is_founder_user(clean):
            clean["role"] = "Founder"
            clean["title"] = "创始人"
            clean["founder"] = True
            clean["permissions"] = default_member_permissions("Founder")
        return clean

    def public_admin_member(member: Dict[str, Any]) -> Dict[str, Any]:
        clean = dict(member)
        if is_founder_user(clean):
            clean["role"] = "Founder"
            clean["title"] = "创始人"
            clean["founder"] = True
            clean["permissions"] = default_member_permissions("Founder")
        return clean

    def public_admin_members() -> List[Dict[str, Any]]:
        return [public_admin_member(member) for member in store.list_admin_members()]

    def generate_invite_code() -> str:
        return f"QF-{secrets.token_hex(3).upper()}-{secrets.token_hex(2).upper()}"

    def normalize_invite_code(value: str) -> str:
        return re.sub(r"[^A-Za-z0-9-]+", "", value.strip().upper())[:32]

    def default_member_permissions(role: str) -> Dict[str, bool]:
        normalized = role.strip().lower()
        if normalized in {"founder", "owner"}:
            return {
                "war_room": True,
                "source_world": True,
                "workspace": True,
                "api_registry": True,
                "member_admin": True,
                "founder_override": True,
                "system_owner": True,
            }
        if normalized == "admin":
            return {
                "war_room": True,
                "source_world": True,
                "workspace": True,
                "api_registry": True,
                "member_admin": True,
            }
        if normalized == "reviewer":
            return {
                "war_room": True,
                "source_world": True,
                "workspace": True,
                "api_registry": False,
                "member_admin": False,
            }
        if normalized == "guest":
            return {
                "war_room": False,
                "source_world": True,
                "workspace": False,
                "api_registry": False,
                "member_admin": False,
            }
        return {
            "war_room": True,
            "source_world": True,
            "workspace": True,
            "api_registry": False,
            "member_admin": False,
        }

    @app.get("/api/admin/members")
    async def admin_members() -> List[Dict[str, Any]]:
        return public_admin_members()

    @app.get("/api/admin/users/{user_id}")
    async def admin_user_lookup(
        user_id: int, authorization: str | None = Header(default=None)
    ) -> Dict[str, Any]:
        current_user_from_header(authorization)
        user = store.get_user(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="User not found.")
        return {"ok": True, "user": public_user(user)}

    @app.post("/api/admin/members")
    async def add_admin_member(
        payload: Dict[str, Any] = Body(...), authorization: str | None = Header(default=None)
    ) -> Dict[str, Any]:
        current_user_from_header(authorization)
        raw_user_id = payload.get("user_id")
        user_id = int(raw_user_id) if str(raw_user_id or "").strip().isdigit() else None
        user = store.get_user(user_id) if user_id is not None else None
        if user_id is not None and not user:
            raise HTTPException(status_code=404, detail="User not found.")
        name = str(payload.get("name") or "").strip()
        if user:
            name = str(user.get("display_name") or user.get("username") or name).strip()
        if not name:
            raise HTTPException(status_code=400, detail="Member name is required.")
        role = str(payload.get("role") or "Developer").strip() or "Developer"
        if is_founder_user(user):
            role = "Founder"
        project_scope = (
            str(payload.get("project_scope") or "QuantumFlow Core").strip()[:120] or "QuantumFlow Core"
        )
        permissions = (
            payload.get("permissions")
            if isinstance(payload.get("permissions"), dict)
            else default_member_permissions(role)
        )
        if role.lower() == "founder":
            permissions = default_member_permissions("Founder")
        invite_code = str(payload.get("invite_code") or "").strip()[:40]
        member = store.add_admin_member(
            name=name[:80],
            user_id=user_id,
            role=role[:80],
            project_scope=project_scope,
            permissions=permissions,
            invite_code=invite_code,
        )
        if user_id is not None:
            store.update_user_access(user_id, role=role[:80], status="active")
            member = next(
                (item for item in public_admin_members() if item["id"] == member["id"]),
                public_admin_member(member),
            )
            member["user"] = public_user(store.get_user(user_id) or {})
        await broadcast({"kind": "admin_members", "data": public_admin_members()})
        return public_admin_member(member)

    @app.patch("/api/admin/members/{member_id}")
    async def update_admin_member(member_id: int, payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        existing = next((item for item in public_admin_members() if item["id"] == member_id), None)
        founder_member = bool(existing and existing.get("founder"))
        permissions = payload.get("permissions") if isinstance(payload.get("permissions"), dict) else None
        member = store.update_admin_member(
            member_id,
            role="Founder"
            if founder_member
            else (str(payload.get("role")).strip() if payload.get("role") else None),
            status=str(payload.get("status")).strip() if payload.get("status") else None,
            project_scope=str(payload.get("project_scope")).strip() if payload.get("project_scope") else None,
            permissions=default_member_permissions("Founder") if founder_member else permissions,
            invite_code=str(payload.get("invite_code")).strip()
            if payload.get("invite_code") is not None
            else None,
        )
        if not member:
            raise HTTPException(status_code=404, detail="Member not found.")
        await broadcast({"kind": "admin_members", "data": public_admin_members()})
        return public_admin_member(member)

    @app.delete("/api/admin/members/{member_id}")
    async def delete_admin_member(member_id: int) -> Dict[str, Any]:
        if not store.delete_admin_member(member_id):
            raise HTTPException(status_code=404, detail="Member not found.")
        await broadcast({"kind": "admin_members", "data": public_admin_members()})
        return {"ok": True, "id": member_id}

    @app.get("/api/projects/rooms")
    async def project_rooms() -> List[Dict[str, Any]]:
        return store.list_project_rooms()

    @app.post("/api/projects/rooms")
    async def create_project_room(
        payload: Dict[str, Any] = Body(...),
        authorization: str | None = Header(default=None),
    ) -> Dict[str, Any]:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="Project room name is required.")
        description = str(payload.get("description") or "").strip()[:500]
        user = current_user_from_header(authorization)
        owner = str(user.get("display_name") or user["username"])
        try:
            room = store.create_project_room(
                name=name[:120],
                description=description,
                owner=owner[:80],
                invite_code=generate_invite_code(),
            )
        except sqlite3.IntegrityError as exc:
            if "project_room.name" not in str(exc):
                raise
            raise HTTPException(status_code=409, detail="房间名称已存在，请换个名称") from exc
        store.join_project_room(int(room["id"]), int(user["id"]), owner, "Owner")
        room["member_count"] = 1
        store.record_task_log(None, "admin", "Project Room", "project_room_created", name, str(room["id"]))
        return room

    @app.post("/api/projects/join")
    async def join_project_room(
        payload: Dict[str, Any] = Body(...),
        authorization: str | None = Header(default=None),
    ) -> Dict[str, Any]:
        user = current_user_from_header(authorization)
        invite_code = normalize_invite_code(str(payload.get("invite_code") or ""))
        if not invite_code:
            raise HTTPException(status_code=400, detail="Invite code is required.")
        room = store.find_project_room_by_invite(invite_code)
        if not room:
            raise HTTPException(status_code=404, detail="Invite code not found or project room is inactive.")
        membership = store.join_project_room(
            int(room["id"]),
            int(user["id"]),
            str(user.get("display_name") or user.get("username") or "Developer"),
            str(user.get("role") or "Developer"),
        )
        store.record_task_log(
            None, "admin", "Project Room", "project_room_joined", room["name"], user["username"]
        )
        return {"ok": True, "room": room, "membership": membership}

    @app.get("/api/projects/my")
    async def my_project_rooms(authorization: str | None = Header(default=None)) -> List[Dict[str, Any]]:
        user = current_user_from_header(authorization)
        return store.list_user_project_rooms(int(user["id"]))

    @app.get("/api/projects/rooms/{room_id}")
    async def project_room_detail(room_id: int) -> Dict[str, Any]:
        room = store.get_project_room(room_id)
        if not room:
            raise HTTPException(status_code=404, detail="Project room not found.")
        return room

    @app.get("/api/projects/rooms/{room_id}/messages")
    async def project_room_messages(room_id: int, limit: int = 100) -> List[Dict[str, Any]]:
        if not store.get_project_room(room_id):
            raise HTTPException(status_code=404, detail="Project room not found.")
        return store.list_project_room_messages(room_id, limit=max(1, min(limit, 200)))

    @app.post("/api/projects/rooms/{room_id}/messages")
    async def create_project_room_message(
        room_id: int,
        payload: Dict[str, Any] = Body(...),
        authorization: str | None = Header(default=None),
    ) -> Dict[str, Any]:
        room = store.get_project_room(room_id)
        if not room:
            raise HTTPException(status_code=404, detail="Project room not found.")
        user = current_user_from_header(authorization)
        text = str(payload.get("text") or "").strip()
        file_name = str(payload.get("file_name") or "").strip()[:180] or None
        kind = str(payload.get("kind") or "chat").strip().lower()
        if kind not in {"chat", "idea", "code", "file"}:
            kind = "chat"
        if not text and not file_name:
            raise HTTPException(status_code=400, detail="Message text or file name is required.")
        message = store.record_project_room_message(
            room_id=room_id,
            user_id=int(user["id"]),
            author=str(user.get("display_name") or user.get("username") or "Developer")[:80],
            kind=kind,
            text=text[:5000] or f"上传文件：{file_name}",
            file_name=file_name,
            code_language=str(payload.get("code_language") or "").strip()[:40] or None,
        )
        await broadcast({"kind": "project_room_message", "room_id": room_id, "data": message})
        return message

    @app.get("/api/admin/apis")
    async def admin_apis() -> List[Dict[str, Any]]:
        return store.list_api_registry()

    @app.post("/api/admin/apis")
    async def add_admin_api(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        method = str(payload.get("method") or "GET").strip().upper()
        path = str(payload.get("path") or "").strip()
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            raise HTTPException(status_code=400, detail="Unsupported API method.")
        if not path.startswith("/api/"):
            raise HTTPException(status_code=400, detail="API path must start with /api/.")
        description = str(payload.get("description") or "").strip()
        record = store.add_api_registry(method=method, path=path[:160], description=description[:300])
        await broadcast({"kind": "admin_apis", "data": store.list_api_registry()})
        return record

    @app.delete("/api/admin/apis/{api_id}")
    async def delete_admin_api(api_id: int) -> Dict[str, Any]:
        if not store.delete_api_registry(api_id):
            raise HTTPException(status_code=404, detail="API not found.")
        await broadcast({"kind": "admin_apis", "data": store.list_api_registry()})
        return {"ok": True, "id": api_id}

    from qflow_app.connections import register_key_login
    register_key_login(app)
    google_routes(app, store, create_user_session, public_user)
