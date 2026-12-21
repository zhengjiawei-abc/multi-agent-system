from __future__ import annotations

import asyncio
import json
import os
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse

from qflow_app.planning import (
    next_station,
)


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

    @app.post("/api/project-deliveries/{delivery_id}/run")
    async def run_project_delivery(delivery_id: int) -> Dict[str, Any]:
        delivery = store.get_project_delivery(delivery_id)
        if not delivery:
            raise HTTPException(status_code=404, detail="Project delivery not found.")
        project_path = Path(str(delivery.get("project_path") or ""))
        if not project_path.exists() or not project_path.is_dir():
            raise HTTPException(status_code=404, detail="Project directory is missing.")

        existing = delivery_runtime_processes.get(delivery_id)
        if existing and existing.get("process") and existing["process"].poll() is None:
            state = project_delivery_runtime_state(delivery_id)
            return {
                "ok": True,
                "status": "running",
                "url": state.get("runtime_url"),
                "delivery": {**delivery, **state},
                "output": "项目 Web UI 已在运行。",
            }

        port = project_delivery_port(delivery_id)
        url = f"http://127.0.0.1:{port}"
        is_frontend_project = (project_path / "package.json").exists()
        install_output = ""
        if is_frontend_project:
            try:
                install_output = install_frontend_dependencies(project_path)
            except (RuntimeError, subprocess.TimeoutExpired) as exc:
                output = str(exc)
                updated = store.update_project_delivery_test(
                    delivery_id,
                    test_status="failed",
                    test_output=output[-4000:],
                )
                store.record_task_log(
                    str(delivery.get("task_id") or ""),
                    "tester",
                    "Runtime Test Environment",
                    "project_runtime_run",
                    str(delivery.get("title") or ""),
                    output[-1000:],
                    status="failed",
                )
                await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
                state = project_delivery_runtime_state(delivery_id)
                return {
                    "ok": False,
                    "status": "failed",
                    "url": url,
                    "delivery": {**(updated or delivery), **state},
                    "output": output,
                }
            command = frontend_project_command(project_path, port)
        else:
            command = [
                str(project_python_exe()),
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        process = subprocess.Popen(
            command,
            cwd=str(project_path),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env={**os.environ, "HOST": "127.0.0.1", "PORT": str(port), "BROWSER": "none"},
            creationflags=creationflags,
        )
        delivery_runtime_processes[delivery_id] = {"process": process, "port": port, "url": url}

        output = ""
        for _ in range(18):
            await asyncio.sleep(0.25)
            if process.poll() is not None:
                output = (process.stdout.read() if process.stdout else "") or "项目运行进程已退出。"
                break
            try:
                probe_url = url if is_frontend_project else f"{url}/api/health"
                await asyncio.to_thread(urllib.request.urlopen, probe_url, timeout=0.6)
                output = (
                    "前端项目脚本已执行，Web UI 已启动，可打开网页界面测试。"
                    if is_frontend_project
                    else "项目 Web UI 已启动，可打开网页界面测试。"
                )
                break
            except Exception:
                continue

        if not output:
            output = "项目进程已启动，健康检查仍在等待中。"
        if install_output:
            output = f"{install_output}\n\n{output}"
        ok = process.poll() is None
        status = "running" if ok else "failed"
        updated = store.update_project_delivery_test(
            delivery_id,
            test_status=status,
            test_output=output[-4000:],
        )
        store.record_task_log(
            str(delivery.get("task_id") or ""),
            "tester",
            "Runtime Test Environment",
            "project_runtime_run",
            str(delivery.get("title") or ""),
            f"{url}\n{output}"[-1000:],
            status="ok" if ok else "failed",
        )
        await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
        state = project_delivery_runtime_state(delivery_id)
        return {
            "ok": ok,
            "status": status,
            "url": url,
            "delivery": {**(updated or delivery), **state},
            "output": output,
        }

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
