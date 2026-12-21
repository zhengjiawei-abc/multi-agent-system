from __future__ import annotations

from typing import Any, Dict

from fastapi import Body, FastAPI, HTTPException

from connector_sender import (
    connector_config,
    save_connector_config,
    send_connector_message,
)
from connectors import (
    normalize_generic_task,
    normalize_wecom_message,
    parse_bot_command,
)


def register(
    app: FastAPI, *, create_inbound_task, handle_feishu_bot_message, runtime_snapshot, store
) -> None:
    @app.post("/api/outbox/{message_id}/mark-sent")
    async def mark_outbox_sent(message_id: int) -> Dict[str, Any]:
        message = store.mark_outbox_sent(message_id)
        if not message:
            raise HTTPException(status_code=404, detail="Outbox message not found.")
        return message

    @app.post("/api/connectors/flush-outbox")
    async def flush_outbox(payload: Dict[str, Any] | None = Body(default=None)) -> Dict[str, Any]:
        payload = payload or {}
        limit = max(1, min(int(payload.get("limit") or 20), 100))
        pending = store.retryable_outbox(limit=limit)
        results = []
        for message in pending:
            send_result = send_connector_message(message)
            if send_result.get("ok"):
                status = "dry_run" if send_result.get("mode") == "dry_run" else "sent"
            else:
                status = "failed"
            updated = store.mark_outbox_sent(int(message["id"]), status=status, result=send_result)
            results.append(updated or {**message, "status": status, "result": send_result})
        return {"processed": len(results), "results": results}

    @app.post("/api/connectors/test-feishu")
    async def test_feishu_connector(payload: Dict[str, Any] | None = Body(default=None)) -> Dict[str, Any]:
        payload = payload or {}
        text = str(
            payload.get("text") or "QuantumFlow 飞书连接测试：如果你看到这条消息，说明机器人已经收到。"
        )
        message = store.enqueue_connector_message(
            connector="feishu",
            event_type="test_message",
            payload={"text": text, "title": "QuantumFlow 飞书连接测试"},
        )
        send_result = send_connector_message(message)
        if send_result.get("ok"):
            status = "dry_run" if send_result.get("mode") == "dry_run" else "sent"
        else:
            status = "failed"
        updated = store.mark_outbox_sent(int(message["id"]), status=status, result=send_result)
        return updated or {**message, "status": status, "result": send_result}

    @app.post("/api/connectors/send-feishu")
    async def send_feishu_manual(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        text = str(payload.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Message text is required.")
        message = store.enqueue_connector_message(
            connector="feishu",
            event_type="manual_message",
            payload={"text": text, "title": "QuantumFlow 鎵嬪姩娑堟伅"},
        )
        send_result = send_connector_message(message)
        if send_result.get("ok"):
            status = "dry_run" if send_result.get("mode") == "dry_run" else "sent"
        else:
            status = "failed"
        updated = store.mark_outbox_sent(int(message["id"]), status=status, result=send_result)
        result_record = updated or {**message, "status": status, "result": send_result}
        loopback = None
        if status in {"sent", "dry_run"} and parse_bot_command(text).name in {"issue", "code"}:
            loopback = await bot_chat(
                {
                    "text": text,
                    "conversation_id": "manual-feishu-loopback",
                    "sender_id": "desktop-user",
                    "message_id": f"manual-feishu-{message['id']}",
                }
            )
        if loopback:
            result_record = {**result_record, "loopback": loopback}
        return result_record

    @app.get("/api/connectors/config")
    async def get_connector_config() -> Dict[str, Any]:
        config = connector_config()
        return {
            "feishu_configured": bool(config.get("feishu_webhook_url")),
            "wecom_configured": bool(config.get("wecom_webhook_url")),
        }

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
        return await handle_feishu_bot_message(synthetic)

    @app.post("/api/connectors/config")
    async def set_connector_config(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        config = save_connector_config(payload)
        return {
            "feishu_configured": bool(config.get("feishu_webhook_url")),
            "wecom_configured": bool(config.get("wecom_webhook_url")),
        }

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
