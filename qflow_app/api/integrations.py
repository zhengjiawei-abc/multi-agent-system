from __future__ import annotations

from typing import Any, Dict
from asyncio import to_thread

from fastapi import Body, Depends, FastAPI, HTTPException, Request

from connector_sender import (
    CHANNELS, connector_state,
    save_connector_config,
    send_connector_message,
)
from connectors import (
    normalize_generic_task,
    normalize_wecom_message,
)


def local_control(request: Request):
    origin = request.headers.get("origin")
    if (not request.client or request.client.host not in {"127.0.0.1", "::1"}
            or request.url.hostname not in {"127.0.0.1", "::1", "localhost"}
            or (origin and origin != str(request.base_url).rstrip("/"))):
        raise HTTPException(403, "请在本机工作台操作群机器人")


def register(
    app: FastAPI, *, create_inbound_task, handle_feishu_bot_message, runtime_snapshot, store
) -> None:
    async def deliver(message):
        result = await to_thread(send_connector_message, message)
        status = "sent" if result.get("ok") else "failed"
        updated = store.mark_outbox_sent(int(message["id"]), status=status, result=result)
        return updated or {**message, "status": status, "result": result}

    @app.post("/api/connectors/flush-outbox", dependencies=[Depends(local_control)])
    async def flush_outbox(payload: Dict[str, Any] | None = Body(default=None)) -> Dict[str, Any]:
        payload = payload or {}
        limit = max(1, min(int(payload.get("limit") or 20), 100))
        pending = store.retryable_outbox(limit=limit)
        results = [await deliver(message) for message in pending]
        return {"processed": len(results), "results": results}

    async def send(channel: str, text: str, event: str):
        if channel not in CHANNELS:
            raise HTTPException(404, "暂不支持该渠道")
        if not text:
            raise HTTPException(400, "请输入消息")
        if not connector_state()[channel + "_configured"]:
            raise HTTPException(409, "请先在群机器人设置中保存有效的 Webhook")
        message = store.enqueue_connector_message(
            connector=channel, event_type=event, payload={"text": text, "title": "QuantumFlow"})
        return await deliver(message)

    @app.post("/api/connectors/test-{channel}", dependencies=[Depends(local_control)])
    async def test_connector(channel: str):
        return await send(channel, "QuantumFlow 群机器人连接测试", "test_message")

    @app.post("/api/connectors/send-{channel}", dependencies=[Depends(local_control)])
    async def send_notification(channel: str, payload: Dict[str, Any] = Body(...)):
        return await send(channel, str(payload.get("text") or "").strip(), "manual_message")

    @app.get("/api/connectors/config")
    async def get_connector_config():
        return connector_state()

    @app.post("/api/bot/chat")
    async def bot_chat(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        text = str(payload.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Message text is required.")
        synthetic = {
            "event": {
                "message": {
                    "content": {"text": text},
                    "chat_id": str(payload.get("conversation_id") or "desktop-chat"),
                    "message_id": str(
                        payload.get("message_id") or f"desktop-{len(store.recent_bot_messages(1)) + 1}"
                    ),
                },
                "sender": {"sender_id": str(payload.get("sender_id") or "desktop-user")},
            }
        }
        return await handle_feishu_bot_message(synthetic, local=True)

    @app.post("/api/connectors/config", dependencies=[Depends(local_control)])
    async def set_connector_config(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        try:
            save_connector_config(payload)
        except (ValueError, OSError):
            raise HTTPException(400, "请核对机器人 Webhook 和本机配置文件权限") from None
        return connector_state()

    @app.post("/api/integrations/inbound")
    async def integration_inbound(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        inbound = normalize_generic_task(payload)
        await create_inbound_task(inbound)
        return runtime_snapshot()

    @app.get("/api/integrations/wecom/callback")
    async def wecom_verify(echostr: str = "") -> Dict[str, str]:
        return {"echostr": echostr}

    @app.post("/api/integrations/wecom/callback")
    async def wecom_callback(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        inbound = normalize_wecom_message(payload)
        await create_inbound_task(inbound)
        return runtime_snapshot()

    @app.post("/api/integrations/feishu/callback")
    async def feishu_callback(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        if "challenge" in payload:
            return {"challenge": payload["challenge"]}
        return await handle_feishu_bot_message(payload)
