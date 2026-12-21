from __future__ import annotations

import socket
from typing import Any, Dict, List

from fastapi import Body, FastAPI, HTTPException

from qflow_app.planning import (
    choose_code_owner,
    next_station,
)


def register(
    app: FastAPI,
    *,
    broadcast,
    current_public_tunnel,
    enqueue_issue_notice,
    get_runtime,
    lan_ip_candidates,
    online_collaborators,
    peer_sessions,
    runtime_snapshot,
    schedule_auto_dispatch,
    store,
    virtual_network_snapshot,
) -> None:
    @app.get("/api/history")
    async def history(limit: int = 20) -> List[Dict[str, Any]]:
        return store.recent(limit=max(1, min(limit, 100)))

    @app.get("/api/adoptions")
    async def adoption_history(limit: int = 20) -> List[Dict[str, Any]]:
        return store.recent_adoptions(limit=max(1, min(limit, 100)))

    @app.get("/api/task-logs")
    async def task_logs(limit: int = 50) -> List[Dict[str, Any]]:
        return store.recent_task_logs(limit=max(1, min(limit, 200)))

    @app.get("/api/issues")
    async def issues(limit: int = 50) -> List[Dict[str, Any]]:
        return store.recent_issues(limit=max(1, min(limit, 200)))

    @app.post("/api/issues/{issue_id}/status")
    async def update_issue_status(issue_id: int, payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        status = str(payload.get("status", "")).strip()
        if not status:
            raise HTTPException(status_code=400, detail="Issue status is required.")
        issue = store.update_issue_status(issue_id, status)
        if not issue:
            raise HTTPException(status_code=404, detail="Issue not found.")
        enqueue_issue_notice(issue, "issue_status_changed")
        return issue

    @app.post("/api/issues/{issue_id}/execute")
    async def execute_issue(
        issue_id: int, payload: Dict[str, Any] | None = Body(default=None)
    ) -> Dict[str, Any]:
        payload = payload or {}
        issue = store.get_issue(issue_id)
        if not issue:
            raise HTTPException(status_code=404, detail="Issue not found.")

        owner_id = str(payload.get("owner_id") or choose_code_owner(issue["title"]) or "master")
        if owner_id not in get_runtime().agents:
            owner_id = "master"
        x, y = next_station(owner_id)
        task = get_runtime().add_task(
            issue["title"],
            owner_id,
            x,
            y,
            source="issue_accepted",
            conversation_id=issue.get("conversation_id"),
            sender_id=issue.get("sender_id"),
        )
        updated = store.update_issue_execution(issue_id, "queued", task.id)
        store.record_task_log(
            task.id,
            owner_id,
            get_runtime().agents[owner_id].role,
            "issue_selected_for_execution",
            issue["title"],
            f"issue_id={issue_id}",
        )
        if updated:
            enqueue_issue_notice(updated, "issue_status_changed")
        await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
        schedule_auto_dispatch("issue_selected_for_execution")
        return {"issue": updated or issue, "task": task.to_dict()}

    @app.post("/api/issues/{issue_id}/reject")
    async def reject_issue(
        issue_id: int, payload: Dict[str, Any] | None = Body(default=None)
    ) -> Dict[str, Any]:
        payload = payload or {}
        reason = str(payload.get("reason") or "Rejected by human operator.").strip()
        issue = store.update_issue_status(issue_id, "rejected")
        if not issue:
            raise HTTPException(status_code=404, detail="Issue not found.")
        store.record_task_log(
            issue.get("task_id"),
            "master",
            "Control Plane",
            "issue_rejected",
            issue["title"],
            reason,
            status="ok",
        )
        enqueue_issue_notice(issue, "issue_status_changed")
        await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
        return issue

    @app.get("/api/outbox")
    async def outbox(limit: int = 50, status: str | None = None) -> List[Dict[str, Any]]:
        return store.recent_outbox(limit=max(1, min(limit, 200)), status=status)

    @app.get("/api/bot/messages")
    async def bot_messages(limit: int = 50) -> List[Dict[str, Any]]:
        return store.recent_bot_messages(limit=max(1, min(limit, 200)))

    @app.get("/api/collaboration/online")
    async def collaboration_online() -> Dict[str, Any]:
        peers = online_collaborators()
        return {"count": len(peers), "peers": peers}

    @app.get("/api/network/virtual")
    async def virtual_network_status() -> Dict[str, Any]:
        return virtual_network_snapshot()

    @app.get("/api/network/lan")
    async def network_lan() -> Dict[str, Any]:
        ips = lan_ip_candidates()
        return {
            "host": ips[0] if ips else "127.0.0.1",
            "port": 8765,
            "urls": [f"http://{ip}:8765" for ip in ips],
            "note": "同一局域网内的朋友可以使用这些地址访问；如果访问不了，请检查防火墙和网络连通性。",
        }

    @app.get("/api/collaboration/comments")
    async def collaboration_comments(limit: int = 80) -> List[Dict[str, Any]]:
        return store.recent_collaboration_comments(limit=max(1, min(limit, 200)))

    @app.post("/api/collaboration/comments")
    async def create_collaboration_comment(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        author = str(payload.get("author") or payload.get("name") or "Guest").strip()[:60] or "Guest"
        text = str(payload.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Comment text is required.")
        kind = str(payload.get("kind") or "suggestion").strip()[:40] or "suggestion"
        target_key = str(payload.get("target_key") or "").strip()[:160] or None
        comment = store.record_collaboration_comment(
            author=author,
            text=text[:2000],
            kind=kind,
            target_key=target_key,
            votes=1 if author != "Guest" else 0,
        )
        await broadcast({"kind": "collaboration_comment", "data": comment})
        return comment

    @app.get("/api/realtime/chat")
    async def realtime_chat(kind: str = "public_chat", limit: int = 120) -> List[Dict[str, Any]]:
        if kind not in {"public_chat", "admin_chat"}:
            raise HTTPException(status_code=400, detail="Unsupported realtime chat kind.")
        return store.recent_collaboration_comments(kind=kind, limit=max(1, min(limit, 200)))

    @app.delete("/api/realtime/chat")
    async def clear_realtime_chat(kind: str = "admin_chat") -> Dict[str, Any]:
        if kind not in {"public_chat", "admin_chat"}:
            raise HTTPException(status_code=400, detail="Unsupported realtime chat kind.")
        deleted = store.clear_collaboration_comments(kind=kind)
        await broadcast({"kind": "chat_cleared", "data": {"kind": kind}})
        return {"ok": True, "kind": kind, "deleted": deleted}

    @app.get("/api/realtime/status")
    async def realtime_status() -> Dict[str, Any]:
        local_host = "127.0.0.1"
        try:
            lan_host = socket.gethostbyname(socket.gethostname())
        except OSError:
            lan_host = local_host
        port = 8765
        return {
            "ok": True,
            "online": online_collaborators(),
            "online_count": len(peer_sessions),
            "virtual_network": virtual_network_snapshot(),
            "local_ws": f"ws://{local_host}:{port}/ws",
            "lan_ws": f"ws://{lan_host}:{port}/ws",
            "public_tunnel": current_public_tunnel(),
            "relay_env": "QUANTUMFLOW_RELAY_URL",
            "channels": ["admin_chat", "public_chat", "project_room_message", "online"],
        }
