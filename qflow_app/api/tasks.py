from __future__ import annotations

from typing import Any, Dict

from datetime import datetime

from fastapi import Body, FastAPI, Header, HTTPException

from qflow_app.review_policy import Policy
from qflow_app.planning import (
    next_station,
)


def register(
    app: FastAPI, *, broadcast, get_runtime, runtime_snapshot, schedule_auto_dispatch, store
) -> None:
    @app.post("/api/tasks")
    async def create_task(payload: Dict[str, Any] = Body(...), authorization: str | None = Header(None)) -> Dict[str, Any]:
        title = str(payload.get("title", "")).strip()
        owner_id = str(payload.get("owner_id", "master")).strip()
        source = str(payload.get("source") or "desktop").strip() or "desktop"
        if not title:
            raise HTTPException(status_code=400, detail="Task title is required.")
        if owner_id not in get_runtime().agents:
            raise HTTPException(status_code=400, detail=f"Unknown owner_id: {owner_id}")

        from qflow_app.connections import Connection, guest_pass
        connection = None
        scheme, _, token = (authorization or "").partition(" ")
        guest = guest_pass(token)
        if guest and payload.get("connection") is None:
            raise HTTPException(403, "临时登录需要指定模型链路")
        if payload.get("connection") is not None:
            if scheme.lower() != "bearer" or not token or not (guest or store.get_session_user(
                    token, datetime.now().isoformat(timespec="seconds"))):
                raise HTTPException(401, detail="请重新登录")
            try:
                connection = Connection.parse(payload["connection"])
            except ValueError:
                raise HTTPException(422, detail="请检查 HTTPS 地址、模型和 API Key") from None
        room_key = None
        if payload.get("room_id") is not None:
            room_id = payload["room_id"]
            if type(room_id) is not int or room_id < 1:
                raise HTTPException(status_code=400, detail="Invalid room ID.")
            scheme, _, token = (authorization or "").partition(" ")
            user = store.get_session_user(token, datetime.now().isoformat(timespec="seconds")) if (
                scheme.lower() == "bearer" and token
            ) else None
            if not user:
                raise HTTPException(status_code=401, detail="请重新登录")
            if not any(r["id"] == room_id for r in store.list_user_project_rooms(int(user["id"]))):
                raise HTTPException(status_code=403, detail="请先通过邀请码加入该房间")
            room_key = f"room:{room_id}"
            source, owner_id = "desktop", "master"
        try:
            policy = Policy.parse(payload.get("review_policy"))
        except ValueError as exc:
            raise HTTPException(422, detail=str(exc)) from exc
        x, y = next_station(owner_id)
        task = get_runtime().add_task(title, owner_id, x, y, source=source, conversation_id=room_key)
        task.connection = connection
        task.review_policy = policy
        store.record_task_log(task.id, owner_id, get_runtime().agents[owner_id].role, "task_created", title)
        data = runtime_snapshot()
        await broadcast({"kind": "snapshot", "data": data})
        schedule_auto_dispatch("desktop_task_created")
        return {**data, "created_task_id": task.id}

    @app.post("/api/tasks/clear")
    async def clear_tasks() -> Dict[str, Any]:
        if any(task.status.value == "active" for task in get_runtime().tasks.values()):
            raise HTTPException(status_code=409, detail="An active task is still running.")
        cleared = get_runtime().clear_tasks()
        store.record_task_log(
            None, "master", "Master", "tasks_cleared", "", f"cleared={cleared}", status="ok"
        )
        data = runtime_snapshot()
        await broadcast({"kind": "snapshot", "data": data})
        return {"ok": True, "cleared": cleared, "snapshot": data}
