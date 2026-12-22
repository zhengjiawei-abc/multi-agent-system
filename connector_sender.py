from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from http.client import HTTPSConnection, HTTPException

ROOT = Path(__file__).resolve().parent
CONNECTOR_CONFIG_PATH = ROOT / "connector.config.json"
CHANNELS = ("feishu", "wecom")


def valid_hook(channel: str, url: str) -> bool:
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    if parsed.scheme != "https" or parsed.fragment or not url.isascii() or not url.isprintable():
        return False
    if channel == "feishu":
        return (parsed.netloc in {"open.feishu.cn", "open.larksuite.com"} and not parsed.query
                and bool(re.fullmatch(r"/open-apis/bot/v2/hook/[\w-]+", parsed.path)))
    return (channel == "wecom" and parsed.netloc == "qyapi.weixin.qq.com"
            and parsed.path == "/cgi-bin/webhook/send" and bool(re.fullmatch(r"key=[\w-]+", parsed.query)))


def connector_config() -> dict[str, str]:
    if not CONNECTOR_CONFIG_PATH.exists():
        return {}
    data = json.loads(CONNECTOR_CONFIG_PATH.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("配置文件格式错误")
    return data


def configured_hook(channel: str) -> str:
    value = connector_config().get(channel + "_webhook_url") or os.getenv(channel.upper() + "_WEBHOOK_URL")
    return str(value or "").strip()


def connector_state() -> dict:
    state = {"version": 2}
    for channel in CHANNELS:
        try:
            url = configured_hook(channel)
            status = "configured" if valid_hook(channel, url) else ("invalid" if url else "missing")
        except (ValueError, OSError):
            status = "unreadable"
        state[channel] = status
        state[channel + "_configured"] = status == "configured"
    return state


def save_connector_config(data: dict[str, Any]) -> None:
    current = connector_config()
    for channel in CHANNELS:
        key = channel + "_webhook_url"
        if key in data:
            url = str(data[key] or "").strip()
            if not valid_hook(channel, url):
                raise ValueError("机器人地址无效")
            current[key] = url
    tmp = CONNECTOR_CONFIG_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CONNECTOR_CONFIG_PATH)


def send_connector_message(message: dict[str, Any]) -> dict:
    channel = message.get("connector")
    if channel not in CHANNELS:
        return {"ok": False, "reason": "该渠道暂不支持群机器人推送"}
    try:
        url = configured_hook(channel)
    except (ValueError, OSError):
        return {"ok": False, "reason": "无法读取本机机器人配置"}
    if not valid_hook(channel, url):
        return {"ok": False, "reason": "请先配置有效的群机器人 Webhook"}
    payload = message.get("payload") or {}
    text = str(payload.get("text") or payload.get("title") or "QuantumFlow")
    body = ({"msg_type": "text", "content": {"text": text}} if channel == "feishu"
            else {"msgtype": "text", "text": {"content": text}})
    # Do not log the request URL: both platforms put credentials in it.
    target = urlsplit(url)
    conn = HTTPSConnection(target.netloc, timeout=8)
    try:
        path = target.path + ("?" + target.query if target.query else "")
        conn.request("POST", path, json.dumps(body, ensure_ascii=False).encode(),
                     {"Content-Type": "application/json; charset=utf-8"})
        response = conn.getresponse()
        result = {"ok": False, "mode": "http", "status": response.status}
        if response.status != 200:
            return {**result, "reason": f"机器人返回 HTTP {response.status}，请检查地址和权限"}
        data = json.loads(response.read(65536))
    except (HTTPException, OSError):
        return {"ok": False, "reason": "无法连接机器人，请检查网络后重试"}
    except ValueError:
        data = None
    finally:
        conn.close()
    if not isinstance(data, dict):
        return {**result, "reason": "机器人响应格式异常"}
    code = data.get("code", data.get("StatusCode")) if channel == "feishu" else data.get("errcode")
    if type(code) is not int:
        return {**result, "reason": "未收到平台确认码"}
    if code != 0:
        return {**result, "reason": f"平台拒绝（{code}），请检查机器人地址、关键词、IP 或签名限制"}
    return {**result, "ok": True, "json": {"code": 0}}
