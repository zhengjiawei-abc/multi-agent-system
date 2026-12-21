"""Local single-process OAuth bridge between the system browser and desktop."""
import base64
import hashlib
import logging
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

CALLBACK = "/api/auth/google/callback"


def _safe_log(record):
    return CALLBACK not in record.getMessage()


def verify(token, audience):
    from google.auth.transport.requests import Request
    from google.oauth2.id_token import verify_oauth2_token
    return verify_oauth2_token(token, Request(), audience)


def google_routes(app: FastAPI, store, session, public):
    logging.getLogger("uvicorn.access").addFilter(_safe_log)
    pending, ready = {}, {}

    def cleanup():
        for cache in (pending, ready):
            for key, entry in list(cache.items()):
                if entry[0] <= time.monotonic():
                    del cache[key]

    @app.post("/api/auth/google/start")
    async def start():
        cleanup()
        client = os.getenv("QF_GOOGLE_CLIENT_ID")
        secret = os.getenv("QF_GOOGLE_CLIENT_SECRET")
        if not client or not secret:
            raise HTTPException(503, "本机未配置 Google 登录，请使用本地账号或按 README 设置 OAuth。")
        if len(pending) + len(ready) >= 64:
            raise HTTPException(429, "登录请求过多，请稍后重试")
        redirect = os.getenv("QF_GOOGLE_REDIRECT_URI", "http://127.0.0.1:8765" + CALLBACK)
        state, verifier, nonce, ticket = [secrets.token_urlsafe(32) for _ in range(4)]
        pending[state] = (time.monotonic() + 300, verifier, nonce, ticket, client, secret, redirect)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        query = urlencode(dict(client_id=client, response_type="code", redirect_uri=redirect,
                               scope="openid", state=state, nonce=nonce, code_challenge=challenge,
                               code_challenge_method="S256", prompt="select_account"))
        return {"url": "https://accounts.google.com/o/oauth2/v2/auth?" + query, "ticket": ticket}

    @app.get(CALLBACK)
    async def callback(state: str = "", code: str = ""):
        cleanup()
        entry = pending.pop(state, None)
        if not entry or not code:
            raise HTTPException(400, "授权取消或已过期，请返回 QuantumFlow 重试")
        _, verifier, nonce, ticket, client, secret, redirect = entry
        try:
            async with httpx.AsyncClient(timeout=15) as http:
                result = await http.post("https://oauth2.googleapis.com/token", data=dict(
                    code=code, client_id=client, client_secret=secret, redirect_uri=redirect,
                    code_verifier=verifier, grant_type="authorization_code"))
                result.raise_for_status()
            claims = await run_in_threadpool(verify, result.json()["id_token"], client)
            subject = claims["sub"]
            if not isinstance(subject, str) or not subject or claims.get("nonce") != nonce:
                raise ValueError
        except Exception:
            raise HTTPException(401, "Google 身份校验失败，请重新登录") from None
        pin = secrets.token_hex(5)
        ready[ticket] = (time.monotonic() + 120, subject, pin)
        return HTMLResponse(
            '<meta charset="utf-8"><title>QuantumFlow</title><main style="text-align:center;margin:18vh auto">'
            '<h1>QuantumFlow</h1>在发起登录的窗口输入一次性确认码（两分钟有效）'
            f'<h2><code>{pin}</code></h2>请勿分享此码。如果不是你本人发起，请关闭此页。</main>',
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                     "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"})

    @app.post("/api/auth/google/finish")
    async def finish(payload: dict):
        cleanup()
        entry = ready.pop(str(payload.get("ticket")), None)
        if not entry or not secrets.compare_digest(entry[2].encode(), str(payload.get("pin")).encode()):
            raise HTTPException(401, "确认码无效或过期，请重新发起 Google 登录")
        user = store.google_user(entry[1])
        if not user or user["status"] != "active":
            raise HTTPException(403, "账号不可用")
        store.touch_user_login(user["id"])
        return {"ok": True, "token": session(user["id"]), "user": public(user)}
