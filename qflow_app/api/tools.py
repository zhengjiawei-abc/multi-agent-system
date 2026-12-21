from __future__ import annotations

import asyncio
import base64
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from fastapi import Body, FastAPI, HTTPException

from qflow_app.planning import (
    extract_json_object,
)
from quantumflow_core import (
    ToolCallingAgent,
)


def register(
    app: FastAPI, *, ROOT, get_runtime, runtime_policy, runtime_runner, store, tool_registry, vision_engine
) -> None:
    def llm_tool_planner(
        agent_id: str,
        goal: str,
        tools: List[Dict[str, Any]],
        steps: List[Any],
    ) -> Dict[str, Any]:
        from LLM import invoke_agent

        observations = [
            {
                "tool": step.tool,
                "ok": step.ok,
                "result": json.dumps(step.result, ensure_ascii=False)[:1800],
            }
            for step in steps[-8:]
        ]
        prompt = f"""你是 QuantumFlow 的 {agent_id} Agent。你正在通过工具完成真实工程任务，而不是只回答问题。

目标：
{goal}

可用工具：
{json.dumps(tools, ensure_ascii=False)}

已执行观察：
{json.dumps(observations, ensure_ascii=False)}

只输出一个 JSON 对象，不能输出 Markdown：
{{"actions":[{{"tool":"工具名","arguments":{{}}}}]}}
或
{{"final":"任务完成说明"}}

规则：
- 每次最多提出 4 个 action。
- 修改文件优先使用 workspace.write。
- 需要安装、构建、测试、启动或调用业务 CLI 时使用 command.run 或 project.verify。
- 对生成项目必须运行验证；不能仅凭代码看起来正确就宣布完成。
- 不读取或输出 API Key、Token、密码、私钥。
- 默认 cwd 为项目工作区相对路径，命令优先传数组。
"""
        return extract_json_object(invoke_agent(agent_id, prompt))

    def record_runtime_tool_log(
        agent_id: str, tool_name: str, arguments: Dict[str, Any], result: Any
    ) -> None:
        payload = json.dumps(arguments, ensure_ascii=False, default=str)
        outcome = json.dumps(result, ensure_ascii=False, default=str)
        store.record_task_log(
            None,
            agent_id or "runtime",
            "Tool Runtime",
            f"tool:{tool_name}",
            payload[:900],
            outcome[-1200:],
            status="ok" if isinstance(result, dict) and result.get("ok") else "failed",
        )

    @app.get("/api/runtime/capabilities")
    async def runtime_capabilities() -> Dict[str, Any]:
        capabilities = await asyncio.to_thread(runtime_runner.capabilities)
        from cc_switch_config import load_codex_provider_config
        from Model import (
            profile_for_agent,
            resolve_provider_key,
        )

        profile = profile_for_agent("master")
        provider_config = load_codex_provider_config()
        llm = {
            "model": profile.model,
            "provider_kind": profile.provider,
            "provider": "local" if provider_config else "environment",
            "base_url": None,
            "has_api_key": bool(resolve_provider_key(profile.provider, "master")),
        }
        return {
            "ok": True,
            "runtime": {
                **capabilities,
                "python": sys.executable,
                "policy": {
                    "workspace_root": str(runtime_policy.workspace_root),
                    "allow_shell": runtime_policy.allow_shell,
                    "allow_dependency_install": runtime_policy.allow_dependency_install,
                },
            },
            "llm": llm,
            "vision": vision_engine.capabilities(),
            "tools": tool_registry.list_tools(),
        }

    @app.get("/api/runtime/tools")
    async def runtime_tools() -> Dict[str, Any]:
        return {"ok": True, "tools": tool_registry.list_tools()}

    @app.post("/api/runtime/tools/execute")
    async def runtime_execute_tool(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        name = str(payload.get("name") or payload.get("tool") or "").strip()
        arguments = payload.get("arguments") or {}
        agent_id = str(payload.get("agent_id") or "runtime")
        if not name:
            raise HTTPException(status_code=400, detail="Tool name is required.")
        if not isinstance(arguments, dict):
            raise HTTPException(status_code=400, detail="Tool arguments must be an object.")
        result = await asyncio.to_thread(tool_registry.execute, name, arguments)
        body = result.to_dict()
        record_runtime_tool_log(agent_id, name, arguments, body)
        return body

    @app.post("/api/runtime/command")
    async def runtime_command(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        command = payload.get("command")
        if not command:
            raise HTTPException(status_code=400, detail="command is required.")
        arguments = {
            "command": command,
            "cwd": payload.get("cwd") or ".",
            "timeout": payload.get("timeout"),
            "shell": bool(payload.get("shell", False)),
            "shell_name": payload.get("shell_name"),
            "env": payload.get("env") or {},
        }
        result = await asyncio.to_thread(tool_registry.execute, "command.run", arguments)
        body = result.to_dict()
        record_runtime_tool_log(
            str(payload.get("agent_id") or "runtime"),
            "command.run",
            arguments,
            body,
        )
        return body

    @app.post("/api/runtime/vision/inspect")
    async def runtime_vision_inspect(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        image_path = str(payload.get("image_path") or "").strip()
        if not image_path:
            raise HTTPException(status_code=400, detail="image_path is required.")
        result = await asyncio.to_thread(
            tool_registry.execute,
            "vision.inspect",
            {"image_path": image_path},
        )
        return result.to_dict()

    @app.post("/api/runtime/assets/upload")
    async def runtime_upload_asset(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        filename = str(payload.get("filename") or "upload.png").strip()
        encoded = str(payload.get("data_base64") or "").strip()
        if not encoded:
            raise HTTPException(status_code=400, detail="data_base64 is required.")
        if encoded.startswith("data:"):
            _, _, encoded = encoded.partition(",")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid base64 image: {exc}") from exc
        if len(raw) > 20 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Image exceeds the 20 MB upload limit.")
        suffix = Path(filename).suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}:
            raise HTTPException(status_code=400, detail="Unsupported image type.")
        safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", Path(filename).stem).strip("-")[:48] or "image"
        target_dir = ROOT / "artifacts" / "uploads"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{datetime.now():%Y%m%d-%H%M%S}-{safe_stem}{suffix}"
        target.write_bytes(raw)
        return {
            "ok": True,
            "path": target.relative_to(ROOT).as_posix(),
            "bytes": len(raw),
            "filename": target.name,
        }

    @app.post("/api/runtime/vision/detect")
    async def runtime_vision_detect(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        image_path = str(payload.get("image_path") or "").strip()
        if not image_path:
            raise HTTPException(status_code=400, detail="image_path is required.")
        arguments = {
            "image_path": image_path,
            "model_path": payload.get("model_path"),
            "confidence": payload.get("confidence", 0.25),
            "save_annotated": payload.get("save_annotated", True),
        }
        result = await asyncio.to_thread(tool_registry.execute, "vision.detect", arguments)
        return result.to_dict()

    @app.post("/api/runtime/vision/ocr")
    async def runtime_vision_ocr(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        image_path = str(payload.get("image_path") or "").strip()
        if not image_path:
            raise HTTPException(status_code=400, detail="image_path is required.")
        arguments = {
            "image_path": image_path,
            "min_confidence": payload.get("min_confidence", 0.5),
            "language": payload.get("language", "auto"),
        }
        result = await asyncio.to_thread(tool_registry.execute, "vision.ocr", arguments)
        body = result.to_dict()
        record_runtime_tool_log(
            str(payload.get("agent_id") or "vision"),
            "vision.ocr",
            arguments,
            body,
        )
        return body

    @app.post("/api/runtime/verify")
    async def runtime_verify_project(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        project_path = str(payload.get("project_path") or "").strip()
        if not project_path:
            raise HTTPException(status_code=400, detail="project_path is required.")
        arguments = {
            "project_path": project_path,
            "allow_install": payload.get("allow_install"),
            "timeout": payload.get("timeout"),
        }
        result = await asyncio.to_thread(tool_registry.execute, "project.verify", arguments)
        body = result.to_dict()
        record_runtime_tool_log(
            str(payload.get("agent_id") or "tester"),
            "project.verify",
            arguments,
            body,
        )
        return body

    @app.post("/api/runtime/agents/run")
    async def runtime_agent_run(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        goal = str(payload.get("goal") or payload.get("task") or "").strip()
        if not goal:
            raise HTTPException(status_code=400, detail="goal is required.")
        agent_id = str(payload.get("agent_id") or "master")
        if agent_id not in get_runtime().agents:
            raise HTTPException(status_code=400, detail=f"Unknown agent: {agent_id}")
        max_steps = max(1, min(int(payload.get("max_steps") or 12), 24))
        actions = payload.get("actions")
        if actions is not None and not isinstance(actions, list):
            raise HTTPException(status_code=400, detail="actions must be an array.")
        agent = ToolCallingAgent(
            agent_id,
            tool_registry,
            max_steps=max_steps,
            stop_on_error=bool(payload.get("stop_on_error", True)),
        )
        if actions:
            run_result = await asyncio.to_thread(agent.run_actions, goal, actions)
        else:
            run_result = await asyncio.to_thread(
                agent.run,
                goal,
                lambda current_goal, tools, steps: llm_tool_planner(
                    agent_id,
                    current_goal,
                    tools,
                    steps,
                ),
            )
        body = run_result.to_dict()
        store.record_task_log(
            None,
            agent_id,
            get_runtime().agents[agent_id].role,
            "tool_agent_run",
            goal,
            json.dumps(body, ensure_ascii=False, default=str)[-1800:],
            status="ok" if body["ok"] else "failed",
        )
        return body
