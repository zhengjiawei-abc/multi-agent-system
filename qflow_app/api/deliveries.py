from __future__ import annotations

import asyncio
import json
import os
import subprocess
from http.client import HTTPConnection, HTTPException as HTTPProtocolError
from pathlib import Path
from typing import Any, Dict, List

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse

from qflow_app.planning import (
    next_station,
)


START_ATTEMPTS = 18


def probe_preview(port: int, frontend: bool) -> str:
    """Probe loopback directly. Do not follow redirects or use system proxies."""
    for path in (("/",) if frontend else ("/api/health", "/")):
        conn = HTTPConnection("127.0.0.1", port, timeout=0.6)
        try:
            conn.request("GET", path)
            with conn.getresponse() as response:
                if response.status != 200:
                    return f"{path} 返回 HTTP {response.status}"
                if path == "/" and ("text/html" not in response.getheader("Content-Type", "").lower()
                                     or not response.read(1)):
                    return "首页没有返回可预览的 HTML"
        except (OSError, HTTPProtocolError):
            return f"{path} 暂未响应"
        finally:
            conn.close()
    return ""


def register(
    app: FastAPI,
    *,
    broadcast,
    delivery_runtime_processes,
    frontend_project_command,
    get_runtime,
    install_frontend_dependencies,
    project_delivery_port,
    project_delivery_runtime_state,
    project_python_exe,
    verify_delivery,
    runtime_snapshot,
    schedule_auto_dispatch,
    store,
    sync_project_data_to_database,
) -> None:
    @app.get("/api/project-deliveries")
    async def project_deliveries(limit: int = 20) -> List[Dict[str, Any]]:
        return store.recent_project_deliveries(limit=max(1, min(limit, 100)))

    @app.post("/api/project-deliveries/clear")
    async def clear_project_deliveries() -> Dict[str, Any]:
        cleared = store.clear_project_deliveries()
        store.record_task_log(
            None,
            "tester",
            "Runtime Test Environment",
            "project_deliveries_cleared",
            "",
            f"cleared={cleared}",
            status="ok",
        )
        data = runtime_snapshot()
        await broadcast({"kind": "snapshot", "data": data})
        return {"ok": True, "cleared": cleared, "snapshot": data}

    @app.post("/api/project-data/sync")
    async def sync_project_data() -> Dict[str, Any]:
        result = await asyncio.to_thread(sync_project_data_to_database)
        store.record_task_log(
            None,
            "master",
            "Project Data Store",
            "project_data_sync",
            "workspace files + configs",
            json.dumps(result, ensure_ascii=False)[:1000],
            status="ok" if result.get("ok") else "partial",
        )
        return result

    @app.get("/api/project-data/summary")
    async def project_data_summary() -> Dict[str, Any]:
        return {"ok": True, "summary": store.project_data_summary()}

    @app.post("/api/project-data/browser-state")
    async def store_browser_project_state(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        items = payload.get("items") if isinstance(payload.get("items"), list) else []
        saved = 0
        for item in items[:200]:
            if not isinstance(item, dict):
                continue
            key = str(item.get("key") or "").strip()[:240]
            if not key:
                continue
            value = item.get("value")
            store.upsert_project_data_item(
                "browser_local_storage",
                key,
                value=value,
                source=str(payload.get("source") or "quantumflow-mvp"),
            )
            saved += 1
        return {"ok": True, "saved": saved, "summary": store.project_data_summary()}

    @app.get("/api/project-deliveries/{delivery_id}/download")
    async def download_project_delivery(delivery_id: int) -> FileResponse:
        delivery = store.get_project_delivery(delivery_id)
        if not delivery:
            raise HTTPException(status_code=404, detail="Project delivery not found.")
        if delivery.get("status") == "failed" or delivery.get("last_test_status") == "failed":
            raise HTTPException(status_code=409, detail="验证失败，不能下载为成品。")
        package_path = Path(str(delivery.get("package_path") or ""))
        if not package_path.exists() or not package_path.is_file():
            raise HTTPException(status_code=404, detail="Project package file is missing.")
        return FileResponse(
            package_path,
            media_type="application/zip",
            filename=package_path.name,
        )

    @app.post("/api/project-deliveries/{delivery_id}/test")
    async def test_project_delivery(delivery_id: int) -> Dict[str, Any]:
        delivery = store.get_project_delivery(delivery_id)
        if not delivery:
            raise HTTPException(status_code=404, detail="Project delivery not found.")
        project_path = Path(str(delivery.get("project_path") or ""))
        if not project_path.exists() or not project_path.is_dir():
            raise HTTPException(status_code=404, detail="Project directory is missing.")

        report = await asyncio.to_thread(verify_delivery, project_path)
        output = report.summary + "\n" + "\n".join(
            f"{step.name}: {step.reason or step.output}" for step in report.steps
        )
        status = "passed" if report.ok else "failed"
        updated = store.update_project_delivery_test(
            delivery_id,
            test_status=status,
            test_output=output[-4000:],
        )
        store.record_task_log(
            str(delivery.get("task_id") or ""),
            "tester",
            "Runtime Test Environment",
            "project_runtime_test",
            str(delivery.get("title") or ""),
            output[-1000:],
            status="ok" if status == "passed" else "failed",
        )
        await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
        delivery_state = {**(updated or delivery), **project_delivery_runtime_state(delivery_id)}
        return {
            "ok": status == "passed",
            "delivery": delivery_state,
            "output": output,
            **project_delivery_runtime_state(delivery_id),
        }

    preview_locks: dict[int, asyncio.Lock] = {}

    @app.post("/api/project-deliveries/{delivery_id}/run")
    async def run_project_delivery(delivery_id: int) -> Dict[str, Any]:
        delivery = store.get_project_delivery(delivery_id)
        if not delivery:
            raise HTTPException(status_code=404, detail="Project delivery not found.")
        project_path = Path(str(delivery.get("project_path") or ""))
        if not project_path.is_dir():
            raise HTTPException(status_code=404, detail="项目目录不存在。")
        async with preview_locks.setdefault(delivery_id, asyncio.Lock()):
            ok, output = await ensure_preview(delivery_id, project_path)
            # Starting a preview must not replace the acceptance report.
            state = project_delivery_runtime_state(delivery_id)
            ok = ok and state.get("runtime_status") == "running"
            store.record_task_log(
                str(delivery.get("task_id") or ""), "tester", "Runtime Test Environment",
                "project_runtime_run", str(delivery.get("title") or ""), output[-1000:],
                status="ok" if ok else "failed",
            )
            await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
            return {"ok": ok, "status": "running" if ok else "failed",
                    "url": state.get("runtime_url") if ok else None,
                    "delivery": {**delivery, **state}, "output": output}

    async def ensure_preview(delivery_id: int, project_path: Path) -> tuple[bool, str]:
        frontend = (project_path / "package.json").is_file()
        info = delivery_runtime_processes.get(delivery_id)
        existing = bool(info and info["process"].poll() is None)
        if not existing:
            try:
                if frontend:
                    await asyncio.to_thread(install_frontend_dependencies, project_path)
                port = project_delivery_port(delivery_id)
                command = frontend_project_command(project_path, port) if frontend else [
                    str(project_python_exe()), "-m", "uvicorn", "app.main:app",
                    "--host", "127.0.0.1", "--port", str(port),
                ]
                process = subprocess.Popen(
                    command, cwd=str(project_path), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                    env={**os.environ, "HOST": "127.0.0.1", "PORT": str(port), "BROWSER": "none"},
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                return False, f"无法启动预览：{exc}"
            info = {"process": process, "port": port, "url": f"http://127.0.0.1:{port}", "status": "starting"}
            delivery_runtime_processes[delivery_id] = info

        error = "服务尚未就绪"
        for attempt in range(2 if existing else START_ATTEMPTS):
            if not existing or attempt:
                await asyncio.sleep(0.25)
            if info["process"].poll() is not None:
                break
            error = await asyncio.to_thread(probe_preview, info["port"], frontend)
            if not error and info["process"].poll() is None:
                info["status"] = "running"
                return True, "首页已响应，可预览。"
        info["status"] = "unavailable"
        code = info["process"].poll()
        if code is not None:
            return False, f"预览进程已退出（退出码 {code}）。"
        return False, f"预览暂不可用：{error}。可稍后重试。"

    @app.post("/api/project-deliveries/{delivery_id}/fix")
    async def fix_project_delivery(delivery_id: int) -> Dict[str, Any]:
        delivery = store.get_project_delivery(delivery_id)
        if not delivery:
            raise HTTPException(status_code=404, detail="Project delivery not found.")
        title = f"修复项目运行环境：{delivery.get('title') or delivery_id}"
        owner_id = "tester" if "tester" in get_runtime().agents else "backend"
        x, y = next_station(owner_id)
        task = get_runtime().add_task(title, owner_id, x, y, source="runtime_fix")
        detail = str(delivery.get("last_test_output") or "请重新测试项目运行环境并修复启动/接口/UI 问题。")[
            -1200:
        ]
        store.record_task_log(
            task.id,
            owner_id,
            get_runtime().agents[owner_id].role,
            "runtime_fix_requested",
            title,
            detail,
            status="queued",
        )
        await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
        schedule_auto_dispatch("runtime_fix_requested")
        return {"ok": True, "task": task.to_dict(), "snapshot": runtime_snapshot()}
