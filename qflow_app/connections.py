"""Per-task, memory-only Chat Completions connection."""
import secrets
import time
from contextvars import ContextVar
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx


@dataclass(frozen=True, repr=False)
class Connection:
    url: str
    model: str
    key: str

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict):
            raise ValueError
        values = [data.get(k) for k in ("url", "model", "key")]
        if not all(isinstance(v, str) and v and len(v) <= 2048 and v.isascii()
                   and all(32 < ord(c) < 127 for c in v) for v in values):
            raise ValueError
        url, model, key = values
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                or any(c in url for c in "\\?#") or parts.port == 0):
            raise ValueError
        return cls(url.rstrip("/"), model, key)

    def complete(self, prompt):
        try:
            response = httpx.post(
                self.url + "/chat/completions",
                headers={"Authorization": "Bearer " + self.key},
                json={"model": self.model, "messages": [{"role": "user", "content": prompt}]},
                timeout=120, follow_redirects=False, trust_env=False,
            )
            response.raise_for_status()
            choice = response.json()["choices"][0]
            content = choice["message"]["content"]
            if choice.get("finish_reason") != "stop" or not isinstance(content, str) or not content.strip():
                raise ValueError
            return content.replace(self.key, "[redacted]")
        except Exception:
            raise RuntimeError("模型链路请求失败或输出不完整，请检查地址、模型和凭据。") from None


current_connection: ContextVar[Connection | None] = ContextVar("task_connection", default=None)

# Model access grants a local, short-lived task pass, never a database account.
_passes = {}


def guest_pass(token):
    now = time.monotonic()
    for expired in [k for k, end in _passes.items() if end <= now]:
        del _passes[expired]
    return token in _passes


def register_key_login(app):
    from fastapi import HTTPException, Request
    from starlette.concurrency import run_in_threadpool

    @app.post("/api/auth/key")
    async def key_login(request: Request, payload: dict):
        if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
            raise HTTPException(403, "API Key 临时登录仅限本机")
        try:
            route = Connection.parse(payload)
        except ValueError:
            raise HTTPException(422, "请检查链路参数") from None
        try:
            await run_in_threadpool(route.complete, "Reply only OK.")
        except RuntimeError:
            raise HTTPException(401, "验证失败，请检查 API Key、模型和链路") from None
        guest_pass("")
        if len(_passes) >= 128:
            raise HTTPException(429, "临时会话过多")
        token = secrets.token_urlsafe(32)
        _passes[token] = time.monotonic() + 8 * 3600
        return {"token": token, "user": {"id": -secrets.randbelow(2**40)-1, "display_name": "API Key 访客",
                "username": "guest", "role": "Guest", "temporary": True}}

    @app.post("/api/auth/key/logout")
    async def key_logout(request: Request):
        _passes.pop(request.headers.get("authorization", "").removeprefix("Bearer "), None)
        return {"ok": True}
