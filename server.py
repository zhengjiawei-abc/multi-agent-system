from __future__ import annotations

from qflow_app.projects.validation import check_team_file
from qflow_app.projects import bundles
from qflow_app.projects.browser import with_browser

import ast
import asyncio
import base64
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from Agent import AgentStatus, QuantumFlowRuntime, default_runtime
from Agent import TaskStatus as TaskStatus
from connector_sender import (
    send_connector_message,
)
from connectors import (
    InboundTask,
    feishu_message_context,
    normalize_feishu_message,
    parse_bot_command,
)
from orchestrator import breaker as agent_breaker
from orchestrator import generate_agent_code
from qflow_app.api import (
    accounts,
    assistant,
    collaboration,
    deliveries,
    integrations,
    pages,
    patches,
    repositories,
    tasks,
    tools,
)
from qflow_app.planning import (
    choose_code_owner,
    default_home,
    extract_json_object,
    next_station,
    score_agent_candidates,
)
from qflow_app.projects.scaffold import (
    business_project_files,
    generated_code_text,
)
from qflow_app.projects.spec import (
    safe_repo_name,
    target_key_for_agent,
)
from qflow_app.projects.validation import (
    inspect_imported_project_runtime,
    is_legacy_stub_artifact,
    validate_generated_code,
    validate_project_delivery,
)
from qflow_app.team import execute_collaborative_dev_task as run_team
from qflow_app.team import is_collaborative_dev_task
from quantumflow_core import (
    CommandRunner,
    ExecutionPolicy,
    ProjectPipeline,
    VisionEngine,
    Workspace,
    build_default_registry,
)
from quantumflow_core.project_pipeline import Artifact
from storage import SnapshotStore

ROOT = Path(__file__).resolve().parent
WEB_ROOT = ROOT / "quantumflow-mvp"
GENERATED_REPOS_ROOT = ROOT / "generated_repos"
DELIVERY_ROOT = ROOT / "generated_repos" / "_deliveries"
PUBLIC_TUNNEL_INFO = ROOT / "public_tunnel.json"
ZEROTIER_NETWORK_ID = "3b19b3a716962eff"
ZEROTIER_HOME = Path("C:/ProgramData/ZeroTier/One")
ZEROTIER_EXE = ZEROTIER_HOME / "zerotier-one_x64.exe"
ZEROTIER_TOKEN = ZEROTIER_HOME / "authtoken.secret"
ZEROTIER_STATUS_FILE = ROOT / "zerotier_status.txt"
CODEX_PROJECT_INDEX_FILE = ROOT / "codex_project_index.json"
INTERNAL_REPO_EXCLUDED_DIRS = {
    ".git",
    ".agents",
    ".codex",
    ".venv",
    ".venv-qflow",
    "__pycache__",
    "node_modules",
    "artifacts",
    "generated_repos",
    "release",
    "tmp_git_source_for_sync.git",
}
INTERNAL_REPO_TEXT_EXTENSIONS = {
    ".bat",
    ".css",
    ".csv",
    ".html",
    ".js",
    ".json",
    ".jsx",
    ".md",
    ".mjs",
    ".ps1",
    ".py",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".vue",
    ".xml",
    ".yaml",
    ".yml",
}
INTERNAL_REPO_TEXT_NAMES = {"Dockerfile", "Makefile", "README", "LICENSE", ".gitignore"}
PROJECT_DATA_SYNC_DIRS = [
    ROOT / "assets",
    ROOT / "docs",
    ROOT / "generated_repos",
    ROOT / "my_db",
    ROOT / "patches",
    ROOT / "quantumflow-mvp",
    ROOT / "qflow_app",
    ROOT / "quantumflow_core",
]
PROJECT_DATA_SYNC_FILES = [
    ROOT / "desktop.config.json",
    ROOT / "codex_project_index.json",
    ROOT / "README.md",
    ROOT / "requirements.txt",
    ROOT / "server.py",
    ROOT / "storage.py",
    ROOT / "Agent.py",
    ROOT / "LLM.py",
    ROOT / "RAG.py",
    ROOT / "connectors.py",
    ROOT / "connector_sender.py",
]
PROJECT_DATA_EXCLUDED_DIRS = {
    ".git",
    ".idea",
    ".venv",
    ".venv-qflow",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    "release",
    "tmp_git_source_for_sync.git",
}
PROJECT_DATA_TEXT_EXTENSIONS = INTERNAL_REPO_TEXT_EXTENSIONS | {".log", ".jsonl"}
PROJECT_DATA_INLINE_TEXT_LIMIT = 1_000_000
PROJECT_DATA_INLINE_BINARY_LIMIT = 512_000

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    seed_codex_foundation_memory()
    schedule_auto_dispatch("startup")
    yield


app = FastAPI(title="QuantumFlow Runtime", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

runtime: QuantumFlowRuntime = default_runtime()
clients: List[WebSocket] = []
peer_sessions: Dict[int, Dict[str, Any]] = {}
run_lock = asyncio.Lock()
store = SnapshotStore(ROOT / "quantumflow.db")
runtime_workspace = Workspace(ROOT)
runtime_policy = ExecutionPolicy.from_env(ROOT)
runtime_runner = CommandRunner(runtime_workspace, runtime_policy)
project_pipeline = ProjectPipeline(runtime_workspace)
vision_engine = VisionEngine(ROOT)
tool_registry = build_default_registry(runtime_workspace, runtime_policy)
patch_candidates: Dict[str, Dict[str, Any]] = {}
auto_dispatch_task: asyncio.Task | None = None
auto_dispatch_requested = False
delivery_runtime_processes: Dict[int, Dict[str, Any]] = {}
SYSTEM_ASSISTANTS: List[Dict[str, Any]] = [
    {
        "id": "codex-assistant",
        "name": "Codex",
        "role": "AI Assistant",
        "kind": "assistant",
        "source": "QuantumFlow / Codex RAG",
        "color": "#2fe098",
        "status": "online",
    }
]
CODEX_KNOWLEDGE_PROFILE: Dict[str, str] = {
    "identity": "QuantumFlow 是一个多智能体协作开发系统，用可视化任务流把人类需求、Agent 分工、代码生成、审查、测试和交付打通。",
    "llm": "LLM 负责理解需求、生成候选方案和解释代码；系统通过上下文、Skill、RAG 和工具调用把模型输出约束到可执行工程流程里。",
    "architecture": "QuantumFlow 采用控制平面和执行平面分离的设计：负责人拆解任务，Frontend/Backend/Tester/Reviewer 等 Agent 分工执行，最终由负责人汇总交付。",
    "codex": "Codex Agent 主要承担代码生成、接口实现、数据库事务、测试修复和工程解释。它应输出可运行代码，而不是只给演示片段。",
    "workflow": "任务进入队列后，负责人先分析需求并拆分任务；Agent 并行开发；Tester 做基础校验；Reviewer 讨论与仲裁；负责人整合成项目包。",
    "quality": "质量门禁包括语法校验、必要文件检查、基础运行说明、可下载交付物和审计记录。失败任务必须回到对应 Agent 修复。",
    "api": "外部入口包括手动任务、飞书 Bot、项目房间和后续企业微信/微信客服/抖音 Connector。所有入口最终统一变成队列任务。",
    "vision": "长期目标是形成一个类似 GitHub 但带多智能体自动协作能力的开源世界，让用户、开发者和 Agent 能共同完成真实项目。",
}
AGENT_MEMORY_ROLES = {
    "agent",
    "assistant",
    "ai assistant",
    "pair agent",
    "ui agent",
    "api agent",
    "qa agent",
    "reviewer",
    "master",
}
PROJECT_LEARN_EXTENSIONS = {
    ".py",
    ".js",
    ".html",
    ".css",
    ".md",
    ".json",
    ".ps1",
    ".bat",
    ".txt",
}
PROJECT_LEARN_EXCLUDED_DIRS = {
    ".git",
    ".venv",
    ".venv-qflow",
    "__pycache__",
    "node_modules",
    "artifacts",
    "generated_repos",
    "release",
    "tmp_git_source_for_sync.git",
}

seed_codex_memory_done = False

if WEB_ROOT.exists():
    app.mount("/static", StaticFiles(directory=WEB_ROOT), name="static")


def seed_codex_foundation_memory() -> None:
    global seed_codex_memory_done
    if seed_codex_memory_done:
        return
    for key, text in CODEX_KNOWLEDGE_PROFILE.items():
        store.record_codex_memory(
            source="QuantumFlow System Design Document",
            role="foundation",
            text=text,
            tags=f"foundation,{key},design-doc",
            pinned=True,
        )
    seed_codex_memory_done = True


def no_cache_file(path: Path) -> FileResponse:
    return FileResponse(
        path,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
        },
    )


def current_public_tunnel() -> Dict[str, Any] | None:
    if not PUBLIC_TUNNEL_INFO.exists():
        return None
    try:
        data = json.loads(PUBLIC_TUNNEL_INFO.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return None
    if not data.get("public_url"):
        return None
    return data


def runtime_snapshot() -> Dict[str, Any]:
    data = runtime.snapshot()
    deliveries = store.recent_project_deliveries(limit=20)
    data["deliveries"] = [
        {
            **delivery,
            "download_url": f"/api/project-deliveries/{delivery['id']}/download",
            **project_delivery_runtime_state(int(delivery["id"])),
        }
        for delivery in deliveries
    ]
    return data


def project_delivery_runtime_state(delivery_id: int) -> Dict[str, Any]:
    runtime_info = delivery_runtime_processes.get(delivery_id)
    if not runtime_info:
        return {}
    process = runtime_info.get("process")
    alive = process and process.poll() is None
    status = runtime_info.get("status", "starting") if alive else "stopped"
    return {
        "runtime_url": runtime_info.get("url") if status == "running" else None,
        "runtime_port": runtime_info.get("port"),
        "runtime_status": status,
    }


def project_delivery_port(delivery_id: int) -> int:
    base_port = 8800 + (delivery_id % 100)
    for offset in range(100):
        port = 8800 + ((base_port - 8800 + offset) % 100)
        if is_port_available(port):
            return port
    raise HTTPException(status_code=409, detail="No free project runtime port is available.")


def is_port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.2)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def project_python_exe() -> Path:
    return Path(sys.executable)


@app.get("/api/snapshot")
async def snapshot() -> Dict[str, Any]:
    return runtime_snapshot()


@app.get("/api/agents/health")
async def agents_health() -> Dict[str, Any]:
    """Live orchestrator health: per-agent success rate, load, breaker state."""
    return {"ok": True, "agents": agent_breaker.snapshot()}


@app.post("/api/agents/arbitrate")
async def arbitrate_agent(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    title = str(payload.get("title") or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="title is required.")
    result = score_agent_candidates(title)
    store.record_task_log(
        None,
        "master",
        "Control Plane",
        "agent_arbitration",
        title,
        f"recommended={result['recommended_agent']}",
    )
    return result


@app.post("/api/reset")
async def reset() -> Dict[str, Any]:
    global runtime
    runtime = default_runtime()
    runtime.record("system", "master", "系统已重置，等待新的用户目标。")
    store.record_task_log(None, "master", "Master", "system_reset", "", "runtime reset")
    await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
    return runtime_snapshot()


@app.post("/api/dispatch-next")
async def dispatch_next() -> Dict[str, Any]:
    await run_next_task()
    return runtime_snapshot()


def online_collaborators() -> List[Dict[str, Any]]:
    seen: set[str] = set()
    peers: List[Dict[str, Any]] = []
    virtual = virtual_network_snapshot()
    for assistant in SYSTEM_ASSISTANTS:
        seen.add(str(assistant["id"]))
        peers.append(dict(assistant))
    for peer in peer_sessions.values():
        peer_id = str(peer.get("id") or peer.get("name") or "guest")
        if peer_id in seen:
            continue
        seen.add(peer_id)
        peers.append(
            {
                "id": peer_id,
                "name": str(peer.get("name") or "Guest"),
                "role": str(peer.get("role") or "Collaborator"),
                "kind": str(peer.get("kind") or "developer"),
                "source": str(peer.get("source") or peer.get("ip") or peer.get("host") or "LAN / WebSocket"),
                "ip": str(peer.get("ip") or ""),
                "host": str(peer.get("host") or ""),
                "status": "online",
                "virtual_network": virtual,
            }
        )
    return peers


def virtual_network_snapshot() -> Dict[str, Any]:
    networks = read_zerotier_networks()
    target = next(
        (item for item in networks if str(item.get("id") or "").lower() == ZEROTIER_NETWORK_ID), None
    )
    status = str(target.get("status") if target else "OFFLINE").upper()
    assigned_ips = target.get("assigned_ips") if target else []
    online = bool(target and status == "OK" and assigned_ips)
    local_peer = {
        "id": f"zt-{ZEROTIER_NETWORK_ID}",
        "name": "ZeroTier 虚拟网络",
        "role": "Virtual Network",
        "kind": "virtual_network",
        "source": f"ZeroTier {ZEROTIER_NETWORK_ID}",
        "status": "online" if online else ("待授权" if status == "ACCESS_DENIED" else "offline"),
        "network_id": ZEROTIER_NETWORK_ID,
        "ip": assigned_ips[0] if assigned_ips else "",
        "raw_status": status,
    }
    return {
        "network_id": ZEROTIER_NETWORK_ID,
        "online": online,
        "status": local_peer["status"],
        "raw_status": status,
        "assigned_ips": assigned_ips,
        "networks": networks,
        "local_peer": local_peer,
    }


def read_zerotier_networks() -> List[Dict[str, Any]]:
    cli_networks = read_zerotier_networks_from_cli()
    if cli_networks:
        return cli_networks
    return read_zerotier_networks_from_status_file()


def read_zerotier_networks_from_cli() -> List[Dict[str, Any]]:
    if not ZEROTIER_EXE.exists() or not ZEROTIER_TOKEN.exists():
        return []
    try:
        token = ZEROTIER_TOKEN.read_text(encoding="utf-8", errors="ignore").strip()
        result = subprocess.run(
            [str(ZEROTIER_EXE), "-q", f"-T{token}", "-j", "listnetworks"],
            text=True,
            capture_output=True,
            timeout=8,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return []
        data = json.loads(result.stdout)
    except Exception:
        return []
    networks = []
    for item in data if isinstance(data, list) else []:
        assigned = []
        for value in item.get("assignedAddresses") or []:
            ip = str(value).split("/", 1)[0]
            if ip:
                assigned.append(ip)
        networks.append(
            {
                "id": str(item.get("nwid") or item.get("id") or ""),
                "name": str(item.get("name") or ""),
                "status": str(item.get("status") or ""),
                "type": str(item.get("type") or ""),
                "device": str(item.get("portDeviceName") or item.get("dev") or ""),
                "assigned_ips": assigned,
            }
        )
    return networks


def read_zerotier_networks_from_status_file() -> List[Dict[str, Any]]:
    if not ZEROTIER_STATUS_FILE.exists():
        return []
    text = ZEROTIER_STATUS_FILE.read_text(encoding="utf-8", errors="ignore")
    networks = []
    for line in text.splitlines():
        if not line.startswith("200 listnetworks "):
            continue
        parts = line.split()
        if len(parts) < 4 or parts[2] == "<nwid>":
            continue
        assigned = []
        for part in parts[7:]:
            if "/" in part and part[0].isdigit():
                assigned.append(part.split("/", 1)[0])
        networks.append(
            {
                "id": parts[2],
                "name": parts[3] if len(parts) > 3 else "",
                "status": parts[4] if len(parts) > 4 else "",
                "type": parts[5] if len(parts) > 5 else "",
                "device": parts[6] if len(parts) > 6 else "",
                "assigned_ips": assigned,
            }
        )
    return networks


def lan_ip_candidates() -> List[str]:
    candidates: set[str] = set()
    try:
        hostname = socket.gethostname()
        for item in socket.getaddrinfo(hostname, None, family=socket.AF_INET):
            ip = item[4][0]
            if not ip.startswith("127."):
                candidates.add(ip)
    except OSError:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(("8.8.8.8", 80))
        ip = probe.getsockname()[0]
        if not ip.startswith("127."):
            candidates.add(ip)
        probe.close()
    except OSError:
        pass
    return sorted(candidates)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    clients.append(websocket)
    peer_id = id(websocket)
    peer_sessions[peer_id] = {
        "id": f"peer-{peer_id}",
        "name": "Guest",
        "role": "Collaborator",
    }
    await websocket.send_json({"kind": "snapshot", "data": runtime_snapshot()})
    await websocket.send_json(
        {"kind": "collaboration_comments", "data": store.recent_collaboration_comments(limit=80)}
    )
    await websocket.send_json(
        {
            "kind": "chat_history",
            "data": {
                "admin_chat": store.recent_collaboration_comments(kind="admin_chat", limit=100),
                "public_chat": store.recent_collaboration_comments(kind="public_chat", limit=120),
            },
        }
    )
    await broadcast({"kind": "online", "data": online_collaborators()})
    try:
        while True:
            message = await websocket.receive_json()
            command = message.get("command")
            if command == "dispatch_next":
                await run_next_task()
            elif command == "reset":
                await reset()
            elif command == "snapshot":
                await websocket.send_json({"kind": "snapshot", "data": runtime_snapshot()})
            elif command == "hello":
                peer_sessions[peer_id] = {
                    "id": str(message.get("client_id") or f"peer-{peer_id}")[:80],
                    "name": str(message.get("name") or "Guest")[:60],
                    "role": str(message.get("role") or "Collaborator")[:60],
                }
                await broadcast({"kind": "online", "data": online_collaborators()})
            elif command == "comment":
                text = str(message.get("text") or "").strip()
                if text:
                    peer = peer_sessions.get(peer_id, {})
                    comment = store.record_collaboration_comment(
                        author=str(peer.get("name") or message.get("name") or "Guest")[:60],
                        text=text[:2000],
                        kind=str(message.get("kind") or "suggestion")[:40],
                        target_key=str(message.get("target_key") or "")[:160] or None,
                        votes=1,
                    )
                    await broadcast({"kind": "collaboration_comment", "data": comment})
            elif command == "chat":
                text = str(message.get("text") or "").strip()
                kind = str(message.get("kind") or "public_chat").strip()
                if kind not in {"public_chat", "admin_chat"}:
                    kind = "public_chat"
                if text:
                    peer = peer_sessions.get(peer_id, {})
                    author_name = str(peer.get("name") or message.get("name") or "Guest")[:60]
                    author_role = str(peer.get("role") or message.get("role") or "Collaborator")[:80]
                    comment = store.record_collaboration_comment(
                        author=author_name,
                        text=text[:2000],
                        kind=kind,
                        target_key=str(
                            message.get("target_key")
                            or ("开发者群聊" if kind == "admin_chat" else "开源世界")
                        )[:160],
                        votes=1,
                    )
                    maybe_learn_external_agent_reply(author_name, author_role, text, kind)
                    await broadcast({"kind": "chat_message", "data": comment})
                    assistant_reply = codex_assistant_reply(text, kind)
                    if assistant_reply:
                        reply = store.record_collaboration_comment(
                            author="Codex",
                            text=assistant_reply[:2000],
                            kind=kind,
                            target_key="AI Assistant",
                            votes=0,
                        )
                        await broadcast({"kind": "chat_message", "data": reply})
            elif command == "clear_chat":
                kind = str(message.get("kind") or "admin_chat").strip()
                if kind not in {"public_chat", "admin_chat"}:
                    kind = "admin_chat"
                store.clear_collaboration_comments(kind=kind)
                await broadcast({"kind": "chat_cleared", "data": {"kind": kind}})
    except WebSocketDisconnect:
        if websocket in clients:
            clients.remove(websocket)
        peer_sessions.pop(peer_id, None)
        await broadcast({"kind": "online", "data": online_collaborators()})


def codex_assistant_reply(text: str, kind: str) -> str | None:
    if kind not in {"admin_chat", "public_chat"}:
        return None
    normalized = text.strip().lower()
    if not normalized:
        return None
    triggers = ("codex", "@codex", "智能助手")
    if not any(trigger in normalized for trigger in triggers):
        return None
    cleaned = re.sub(r"@?codex", "", text, flags=re.IGNORECASE).strip() or text.strip()
    cleaned_normalized = cleaned.lower()
    if any(word in cleaned_normalized for word in ("你好", "hello", "hi", "在吗")):
        return f"我在，并已加载 QuantumFlow 知识库。{CODEX_KNOWLEDGE_PROFILE['identity']}"
    if any(word in cleaned_normalized for word in ("状态", "status", "在线")):
        return f"我在线，当前通道里有 {len(online_collaborators())} 个开发者与智能体。"
    return codex_llm_or_local_reply(cleaned)


def codex_llm_or_local_reply(text: str) -> str:
    rag_context = format_codex_rag_prompt_context(text)
    try:
        from LLM import MissingModelKey, invoke_codex_rag

        reply = invoke_codex_rag(text, rag_context)
        if reply:
            return reply[:2000]
    except MissingModelKey:
        pass
    except Exception:
        pass
    return codex_knowledge_reply(text)


def maybe_learn_external_agent_reply(author: str, role: str, text: str, kind: str) -> None:
    normalized_author = author.strip().lower()
    normalized_role = role.strip().lower()
    if normalized_author == "codex" or "codex" in normalized_author:
        return
    if len(text.strip()) < 24:
        return
    looks_like_agent = (
        "agent" in normalized_role or normalized_role in AGENT_MEMORY_ROLES or "assistant" in normalized_role
    )
    if not looks_like_agent:
        return
    learn_codex_memory(
        source=f"{kind}:{author}",
        role=role or "External Agent",
        text=text[:4000],
        tags=f"external-agent,{kind},{role}",
    )


def learn_codex_memory(
    source: str, role: str, text: str, tags: str = "external-agent,learned"
) -> Dict[str, Any]:
    return store.record_codex_memory(
        source=source,
        role=role,
        text=text,
        tags=tags,
        pinned=False,
    )


def index_project_for_codex(limit: int = 120) -> Dict[str, Any]:
    files = list(iter_project_learning_files(limit))
    memories: List[Dict[str, Any]] = []
    total_bytes = 0
    fallback_used = False
    for path in files:
        try:
            raw = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        total_bytes += len(raw.encode("utf-8", errors="ignore"))
        relative = path.relative_to(ROOT).as_posix()
        text = summarize_project_file(relative, raw)
        memory, used_fallback = record_project_index_memory(
            source=f"project:{relative}",
            role="Project Index",
            text=text[:4000],
            tags=f"project-index,{path.suffix.lstrip('.').lower() or 'text'}",
        )
        fallback_used = fallback_used or used_fallback
        memories.append(memory)
    db_memory = summarize_project_database()
    if db_memory:
        memory, used_fallback = record_project_index_memory(
            source="project:quantumflow.db",
            role="Project Database Schema",
            text=db_memory[:4000],
            tags="project-index,database,sqlite",
        )
        fallback_used = fallback_used or used_fallback
        memories.append(memory)
    return {
        "file_count": len(files),
        "memory_count": len(memories),
        "total_bytes": total_bytes,
        "sample_sources": [memory["source"] for memory in memories[:8]],
        "mode": "project-rag-index-json" if fallback_used else "project-rag-index",
        "note": "这是项目级 RAG/上下文索引，不是重新预训练模型权重。",
    }


def record_project_index_memory(source: str, role: str, text: str, tags: str) -> tuple[Dict[str, Any], bool]:
    try:
        return (
            store.record_codex_memory(
                source=source,
                role=role,
                text=text,
                tags=tags,
                pinned=False,
            ),
            False,
        )
    except Exception:
        memory = upsert_project_index_json(source=source, role=role, text=text, tags=tags)
        return memory, True


def load_project_index_json() -> List[Dict[str, Any]]:
    if not CODEX_PROJECT_INDEX_FILE.exists():
        return []
    try:
        data = json.loads(CODEX_PROJECT_INDEX_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
    except Exception:
        return []
    return []


def save_project_index_json(memories: List[Dict[str, Any]]) -> None:
    CODEX_PROJECT_INDEX_FILE.write_text(json.dumps(memories, ensure_ascii=False, indent=2), encoding="utf-8")


def upsert_project_index_json(source: str, role: str, text: str, tags: str) -> Dict[str, Any]:
    memories = load_project_index_json()
    created_at = datetime.now().isoformat(timespec="seconds")
    existing = next(
        (
            item
            for item in memories
            if item.get("source") == source and item.get("role") == role and item.get("tags") == tags
        ),
        None,
    )
    if existing:
        existing.update({"text": text, "created_at": created_at, "pinned": False})
        memory = existing
    else:
        memory = {
            "id": f"json-{len(memories) + 1:04d}",
            "source": source,
            "role": role,
            "text": text,
            "tags": tags,
            "pinned": False,
            "created_at": created_at,
        }
        memories.append(memory)
    save_project_index_json(memories)
    return memory


def iter_project_learning_files(limit: int) -> List[Path]:
    priority = [
        ROOT / "README.md",
        ROOT / "server.py",
        ROOT / "storage.py",
        ROOT / "Agent.py",
        ROOT / "LLM.py",
        ROOT / "RAG.py",
        ROOT / "quantumflow-mvp" / "index.html",
        ROOT / "quantumflow-mvp" / "app.js",
        ROOT / "quantumflow-mvp" / "styles.css",
        ROOT / "Multi-Agent" / "docs" / "multi-agent-design.md",
    ]
    selected: List[Path] = []
    seen: set[Path] = set()
    for path in priority:
        if path.exists() and path.is_file():
            selected.append(path)
            seen.add(path.resolve())
    for path in ROOT.rglob("*"):
        if len(selected) >= limit:
            break
        if not path.is_file() or path.suffix.lower() not in PROJECT_LEARN_EXTENSIONS:
            continue
        if any(part in PROJECT_LEARN_EXCLUDED_DIRS for part in path.relative_to(ROOT).parts):
            continue
        resolved = path.resolve()
        if resolved in seen:
            continue
        if path.stat().st_size > 420_000:
            continue
        selected.append(path)
        seen.add(resolved)
    return selected[:limit]


def summarize_project_file(relative: str, raw: str) -> str:
    lines = raw.splitlines()
    interesting: List[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if (
            stripped.startswith(
                ("# ", "## ", "### ", "def ", "class ", "async def ", "@app.", "function ", "const ", "let ")
            )
            or 'id="' in stripped
            or 'class="' in stripped
        ):
            interesting.append(stripped[:220])
        if len(interesting) >= 80:
            break
    excerpt = "\n".join(interesting) if interesting else "\n".join(lines[:80])
    return f"Project file: {relative}\nPurpose signals and key symbols:\n{excerpt[:3600]}"


def summarize_project_database() -> str:
    db_path = ROOT / "quantumflow.db"
    if not db_path.exists():
        return ""
    try:
        with sqlite3.connect(db_path) as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
            blocks = []
            for (name,) in tables[:40]:
                columns = conn.execute(f"PRAGMA table_info({name})").fetchall()
                column_text = ", ".join(f"{column[1]}:{column[2]}" for column in columns)
                blocks.append(f"{name}({column_text})")
            return "QuantumFlow SQLite schema learned by Codex:\n" + "\n".join(blocks)
    except Exception as error:
        return f"QuantumFlow SQLite schema scan failed: {error}"


def project_data_file_kind(path: Path) -> str:
    parts = path.relative_to(ROOT).parts if path.is_relative_to(ROOT) else path.parts
    if path in PROJECT_DATA_SYNC_FILES:
        return "config" if path.suffix.lower() == ".json" else "source"
    if parts and parts[0] == "generated_repos":
        return "generated_repo"
    if parts and parts[0] == "my_db":
        return "rag_store"
    if parts and parts[0] == "quantumflow-mvp":
        return "frontend"
    if parts and parts[0] == "docs":
        return "document"
    if parts and parts[0] == "assets":
        return "asset"
    if parts and parts[0] == "patches":
        return "patch"
    return "project"


def should_sync_project_file(path: Path) -> bool:
    if path.name.lower().startswith("connector.config.json"):
        return False
    try:
        relative_parts = path.relative_to(ROOT).parts
    except ValueError:
        return False
    if any(part in PROJECT_DATA_EXCLUDED_DIRS for part in relative_parts):
        return False
    if path.name.endswith((".pyc", ".pyo")):
        return False
    return path.is_file()


def iter_project_data_files() -> List[Path]:
    selected: Dict[str, Path] = {}
    for path in PROJECT_DATA_SYNC_FILES:
        if should_sync_project_file(path):
            selected[str(path.resolve())] = path
    for root in PROJECT_DATA_SYNC_DIRS:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if should_sync_project_file(path):
                selected[str(path.resolve())] = path
    return sorted(selected.values(), key=lambda item: str(item.relative_to(ROOT)).lower())


def sync_project_file_to_database(path: Path) -> Dict[str, Any]:
    relative = str(path.relative_to(ROOT)).replace("\\", "/")
    size = path.stat().st_size
    suffix = path.suffix.lower()
    is_text = suffix in PROJECT_DATA_TEXT_EXTENSIONS or path.name in INTERNAL_REPO_TEXT_NAMES
    content_text = None
    content_base64 = None
    stored_mode = "metadata"
    if size > max(PROJECT_DATA_INLINE_TEXT_LIMIT, PROJECT_DATA_INLINE_BINARY_LIMIT):
        digest = hash_project_file(path)
    else:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
    if is_text and size <= PROJECT_DATA_INLINE_TEXT_LIMIT:
        raw = path.read_bytes() if "raw" not in locals() else raw
        content_text = raw.decode("utf-8", errors="replace")
        stored_mode = "text"
    elif not is_text and size <= PROJECT_DATA_INLINE_BINARY_LIMIT:
        raw = path.read_bytes() if "raw" not in locals() else raw
        content_base64 = base64.b64encode(raw).decode("ascii")
        stored_mode = "base64"
    return store.upsert_project_file_snapshot(
        path=relative,
        kind=project_data_file_kind(path),
        size_bytes=size,
        sha256=digest,
        content_text=content_text,
        content_base64=content_base64,
        stored_mode=stored_mode,
    )


def hash_project_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sync_project_data_to_database() -> Dict[str, Any]:
    synced = 0
    failed: List[Dict[str, str]] = []
    for path in iter_project_data_files():
        try:
            sync_project_file_to_database(path)
            synced += 1
        except Exception as error:
            failed.append({"path": str(path.relative_to(ROOT)).replace("\\", "/"), "error": str(error)})

    config_files = {
        "desktop.config.json": ROOT / "desktop.config.json",
        "codex_project_index.json": ROOT / "codex_project_index.json",
    }
    for key, path in config_files.items():
        if not path.exists():
            continue
        try:
            text = path.read_text(encoding="utf-8")
            try:
                value = json.loads(text)
                store.upsert_project_data_item(
                    "file_config", key, value=value, source=str(path.relative_to(ROOT))
                )
            except json.JSONDecodeError:
                store.upsert_project_data_item(
                    "file_config", key, value_text=text, source=str(path.relative_to(ROOT))
                )
        except Exception as error:
            failed.append({"path": key, "error": str(error)})

    summary = store.project_data_summary()
    return {"ok": not failed, "synced_files": synced, "failed": failed[:20], "summary": summary}


def retrieve_codex_memories(query: str, limit: int = 5) -> List[Dict[str, Any]]:
    seed_codex_foundation_memory()
    try:
        memories = store.recent_codex_memories(limit=200)
    except Exception:
        memories = []
    memories = [*memories, *load_project_index_json()]
    terms = rag_terms(query)
    scored = []
    for memory in memories:
        haystack = f"{memory.get('text', '')} {memory.get('tags', '')} {memory.get('role', '')}".lower()
        score = 8 if memory.get("pinned") else 0
        score += sum(2 for term in terms if term in haystack)
        if memory.get("pinned") or score > 0:
            scored.append((score, int(memory.get("id") or 0), memory))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    pinned = [item for _, _, item in scored if item.get("pinned")][:2]
    learned = [item for _, _, item in scored if not item.get("pinned")][:limit]
    merged = []
    seen = set()
    for item in [*pinned, *learned]:
        key = item.get("id")
        if key in seen:
            continue
        seen.add(key)
        merged.append(item)
    return merged[: max(limit, 3)]


def rag_terms(text: str) -> set[str]:
    lowered = text.lower()
    terms = {part for part in re.split(r"[\s,，。.!?！？:：/\\-]+", lowered) if len(part) >= 2}
    chinese = re.findall(r"[\u4e00-\u9fff]{2,}", lowered)
    terms.update(chinese)
    return terms


def codex_knowledge_reply(text: str) -> str:
    normalized = text.lower()
    arithmetic = answer_simple_arithmetic(text)
    if arithmetic:
        return arithmetic
    if any(
        keyword in normalized
        for keyword in ("学习整个项目", "学习项目", "预训练", "训练整个项目", "项目知识库", "索引整个项目")
    ):
        rag_context = format_codex_rag_context(text)
        return (
            "可以把整个项目交给 Codex 学习，但这里做的是项目级 RAG/上下文索引，不是重新预训练模型权重。系统会扫描源码、前端页面、设计文档和 SQLite 表结构，写入 codex_memory；之后回答时会检索这些项目记忆再组织答案。"
            + rag_context
        )
    topic_matrix = [
        (
            (
                "架构",
                "系统",
                "分层",
                "control",
                "plane",
                "master",
                "slave",
                "pulsar",
                "redis",
                "vector",
                "graph",
                "k8s",
            ),
            "architecture",
        ),
        (("codex", "后端", "api", "数据库", "事务", "权重"), "codex"),
        (("rag", "skill", "提示词", "系统提示", "训练", "知识库", "context"), "llm"),
        (("自愈", "gap", "测试", "qa", "错误", "修复", "路由"), "quality"),
        (("流程", "交付", "步骤", "闭环", "沙箱", "git", "环境"), "workflow"),
        (("投票", "仲裁", "human", "否决", "gemini", "opencode"), "api"),
        (("愿景", "社区", "开源", "github", "未来"), "vision"),
    ]
    for keywords, key in topic_matrix:
        if any(keyword in normalized for keyword in keywords):
            reply = CODEX_KNOWLEDGE_PROFILE[key]
            rag_context = format_codex_rag_context(text)
            if rag_context:
                reply += rag_context
            if key == "llm":
                reply += " 这里做的是工程化知识注入，不是重新训练模型权重。"
            return reply
    rag_context = format_codex_rag_context(text)
    return (
        "收到。按 QuantumFlow 设计，我会先把问题拆成目标、上下文、执行 Agent、沙箱验证和验收标准；涉及后端 API/数据库时由 Codex 主导，涉及 UI 交互时交给前端 Agent，并由负责人仲裁。"
        + rag_context
    )


def answer_simple_arithmetic(text: str) -> str:
    expression = re.sub(r"[=？?]", "", text).strip()
    if (
        not expression
        or not re.fullmatch(r"[\d+\-*/().\s]+", expression)
        or not re.search(r"[+\-*/]", expression)
    ):
        return ""
    try:
        tree = ast.parse(expression, mode="eval")
        value = _eval_arithmetic_node(tree.body)
    except Exception:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _eval_arithmetic_node(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval_arithmetic_node(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        left = _eval_arithmetic_node(node.left)
        right = _eval_arithmetic_node(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if right == 0:
            raise ZeroDivisionError
        return left / right
    raise ValueError("unsupported arithmetic")


def format_codex_rag_context(query: str) -> str:
    memories = retrieve_codex_memories(query, limit=4)
    learned = [memory for memory in memories if not memory.get("pinned")]
    if not learned:
        return ""
    snippets = []
    for memory in learned[:2]:
        text = str(memory.get("text") or "").strip().replace("\n", " ")
        snippets.append(f"{memory.get('role')}: {text[:120]}")
    return " 我还参考了外部 Agent 的历史回答：" + "；".join(snippets)


def format_codex_rag_prompt_context(query: str) -> str:
    memories = retrieve_codex_memories(query, limit=8)
    lines = []
    for index, memory in enumerate(memories[:8], start=1):
        role = str(memory.get("role") or "Memory")
        tags = str(memory.get("tags") or "")
        text = str(memory.get("text") or "").strip().replace("\n", " ")
        pinned = "pinned" if memory.get("pinned") else "learned"
        lines.append(f"{index}. [{pinned} / {role} / {tags}] {text[:700]}")
    return "\n".join(lines)


async def run_next_task() -> None:
    await drain_pending_tasks("manual_dispatch")


async def run_task_by_id(task_id: str) -> None:
    await drain_pending_tasks(f"task_received:{task_id}")


def schedule_auto_dispatch(reason: str = "task_received") -> None:
    global auto_dispatch_requested, auto_dispatch_task
    auto_dispatch_requested = True
    if auto_dispatch_task and not auto_dispatch_task.done():
        return
    auto_dispatch_task = asyncio.create_task(drain_pending_tasks(reason))


async def drain_pending_tasks(reason: str = "manual_dispatch") -> None:
    global auto_dispatch_requested
    await asyncio.sleep(0.15)
    while True:
        auto_dispatch_requested = False
        async with run_lock:
            while True:
                task = runtime.dispatch_next()
                await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
                if task is None:
                    break
                store.record_task_log(
                    task.id,
                    task.owner_id,
                    runtime.agents[task.owner_id].role,
                    "auto_dispatch",
                    task.title,
                    reason,
                )
                await execute_task(task)
        if not auto_dispatch_requested:
            return
        reason = "queued_task_received"


async def execute_task(task: Any) -> None:
    from qflow_app.connections import current_connection
    marker = current_connection.set(getattr(task, "connection", None))
    try:
        await _run_task(task)
    finally:
        task.connection = None
        current_connection.reset(marker)


async def _run_task(task: Any) -> None:
    if is_collaborative_dev_task(task):
        await execute_collaborative_dev_task(task)
        return

    agent = runtime.agents[task.owner_id]
    store.record_task_log(task.id, task.owner_id, agent.role, "dispatch", task.title, "task dispatched")
    issue = store.update_issue_status_by_task_id(task.id, "active")
    if issue:
        enqueue_issue_notice(issue, "agent_dispatch")
    runtime.start_work(task.id)
    await broadcast({"kind": "snapshot", "data": runtime_snapshot()})
    await asyncio.sleep(0.8)

    artifact = await asyncio.to_thread(record_generated_code_for_task, task.id)
    runtime.record("code_generated", task.owner_id, f"自动生成代码产物：{artifact['target_key']}", task.id)
    runtime.complete_task(task.id)
    issue = store.update_issue_status_by_task_id(task.id, "done")
    if issue:
        enqueue_issue_notice(issue, "agent_done")
    agent.x, agent.y = default_home(task.owner_id)
    store.record_task_log(task.id, task.owner_id, agent.role, "done", task.title, "task completed")
    runtime.archive_completed_task(task.id)
    await broadcast({"kind": "snapshot", "data": runtime_snapshot()})


def verify_delivery(project_path: Path):
    """Re-test a clean copy so tests cannot populate the running app's database."""
    import tempfile
    import shutil

    project_path = runtime_workspace.resolve(project_path)
    if (project_path / "package.json").exists():
        return with_browser(project_pipeline.verifier.verify(project_path, allow_install=False, timeout=90), project_path)
    DELIVERY_ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DELIVERY_ROOT) as folder:
        copy = Path(folder) / "project"
        shutil.copytree(project_path, copy, ignore=shutil.ignore_patterns(
            "__pycache__", "*.db", "*.sqlite*", ".pytest_cache", ".git", ".venv", "node_modules"
        ))
        return with_browser(project_pipeline.verifier.verify(copy, allow_install=False, timeout=90), copy)


def repair_feedback(steps) -> Dict[str, str]:
    """Only actionable failures go back to implementation, not missing tools."""
    failures = []
    for step in steps:
        if step.status != "failed":
            continue
        if step.name not in {"python.pytest", "python.fastapi-smoke", "python.compile",
                             "node.build", "node.test", "node.syntax", "browser.flow"}:
            continue
        detail = (step.output or "").strip()
        reason = (step.reason or "").strip()
        if not (detail or reason):
            continue
        row = {"step": step.name, "output": (detail or reason)[-3000:]}
        if reason and reason != detail and detail:
            row["reason"] = reason[:500]
        failures.append(row)
    if not failures:
        return {}
    client = any(row["step"].startswith(("browser.", "node.")) for row in failures)
    return {"repair_owner": "frontend" if client else "backend",
            "repair_evidence": json.dumps(failures, ensure_ascii=False)}


def build_project_delivery(task_id: str, title: str) -> Dict[str, Any]:
    DELIVERY_ROOT.mkdir(parents=True, exist_ok=True)
    slug = safe_repo_name(title.lower())[:48] or f"task-{task_id}"
    project_name = f"{slug}-{task_id}".replace("--", "-")
    project_path = (DELIVERY_ROOT / project_name).resolve()
    package_path = (DELIVERY_ROOT / f"{project_name}.zip").resolve()
    project_relative = project_path.relative_to(ROOT).as_posix()
    base_files = business_project_files(title, task_id)
    artifacts = [
        Artifact(
            target_key=str(item["target_key"]),
            code_text=str(item["code_text"]),
            agent_id=str(item["agent_id"]),
        )
        for item in store.code_artifacts_for_task(task_id)
        if item.get("status") == "validated" and not is_legacy_stub_artifact(item)
    ]
    for item in artifacts:
        relative = item.target_key.removeprefix("project/")
        main = target_key_for_agent(item.agent_id, title).removeprefix("project/")
        if item.target_key != "project/" + relative or not bundles.allowed(item.agent_id, main, relative):
            raise ValueError("非法项目路径")
        base_files[relative] = item.code_text
    auto_install = os.getenv("QF_AUTO_VERIFY_INSTALL", "0").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    runtime_result = project_pipeline.build_and_verify(
        project_relative,
        base_files,
        artifacts=artifacts,
        verify_timeout=int(os.getenv("QF_PROJECT_VERIFY_TIMEOUT", "90")),
        allow_install=auto_install,
        retain_failed=True,
    )
    browser_result = ""
    if runtime_result.ok and runtime_result.verification and not runtime_result.rejected_artifacts:
        report = with_browser(runtime_result.verification, project_path)
        runtime_result.ok, runtime_result.summary = report.ok, report.summary
        if report.steps and report.steps[-1].name == "browser.flow":
            browser_result = report.steps[-1].reason or report.steps[-1].output
    static_validation = validate_project_delivery(project_path)
    required = {target_key_for_agent(role, title) for role in ("master", "frontend", "backend", "tester", "reviewer")}
    required.add("project/" + bundles.PLAN)
    artifact_integrity_ok = required.issubset(runtime_result.used_artifacts) and not runtime_result.rejected_artifacts
    # Ship the sources that were reviewed, never files changed by a test run.
    for relative, expected in base_files.items():
        path = project_path / relative
        if (not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(project_path)
                or path.read_text("utf8", errors="replace") != expected.replace("\r\n", "\n")):
            artifact_integrity_ok = False
            break
    verified = bool(runtime_result.ok and static_validation["ok"] and artifact_integrity_ok)
    validation_text = f"{static_validation['reason']} Runtime verification: {runtime_result.summary}"
    if not artifact_integrity_ok:
        validation_text += " Required team files missing or rejected."
    if runtime_result.used_artifacts:
        validation_text += f" Applied agent artifacts: {', '.join(runtime_result.used_artifacts[:8])}."
    if runtime_result.rejected_artifacts:
        validation_text += f" Rejected after execution: {', '.join(runtime_result.rejected_artifacts[:8])}."

    store.record_task_log(
        task_id,
        "tester",
        "Runtime Verifier",
        "project_runtime_verification",
        title,
        runtime_result.summary,
        status="ok" if runtime_result.ok and artifact_integrity_ok else "failed",
    )
    if package_path.exists():
        package_path.unlink()
    if verified:
        with zipfile.ZipFile(package_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for relative in base_files:
                file_path = project_path / relative
                archive.writestr(file_path.relative_to(project_path.parent).as_posix(), base_files[relative])

    delivery = store.record_project_delivery(
        task_id=task_id,
        title=title,
        package_name=package_path.name,
        package_path=str(package_path),
        project_path=str(project_path),
        status="ready" if verified else "failed",
        validation=validation_text[-12000:],
    )
    updated = store.update_project_delivery_test(
        int(delivery["id"]),
        test_status="passed" if verified else "failed",
        test_output=json.dumps(runtime_result.to_dict(), ensure_ascii=False, default=str)[-12000:],
    )
    record = {**(updated or delivery), "browser_result": browser_result}
    if not verified and artifact_integrity_ok and runtime_result.verification:
        return {**record, **repair_feedback(runtime_result.verification.steps)}
    return record


def register_imported_project_delivery(
    project_path: Path, repo_name: str, mode: str
) -> Dict[str, Any] | None:
    validation = inspect_imported_project_runtime(project_path)
    if not validation["ok"]:
        store.record_task_log(
            None,
            "master",
            "Git Bridge",
            "git_import_runtime_skipped",
            repo_name,
            validation["reason"],
            status="failed",
        )
        return None

    DELIVERY_ROOT.mkdir(parents=True, exist_ok=True)
    safe_name = safe_repo_name(repo_name)
    package_path = DELIVERY_ROOT / f"{safe_name}-import.zip"
    if package_path.exists():
        package_path.unlink()
    with zipfile.ZipFile(package_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for file_path in project_path.rglob("*"):
            if not file_path.is_file():
                continue
            if any(part in INTERNAL_REPO_EXCLUDED_DIRS for part in file_path.relative_to(project_path).parts):
                continue
            archive.write(file_path, file_path.relative_to(project_path.parent))

    return store.record_project_delivery(
        task_id=f"git-sync:{safe_name}",
        title=f"导入项目：{repo_name}",
        package_name=package_path.name,
        package_path=str(package_path),
        project_path=str(project_path),
        status="ready",
        validation=f"{mode} 完成。{validation['reason']}",
    )


def frontend_project_command(project_path: Path, port: int) -> List[str]:
    package_path = project_path / "package.json"
    try:
        package_data = json.loads(package_path.read_text(encoding="utf-8"))
    except Exception:
        package_data = {}
    scripts = package_data.get("scripts") if isinstance(package_data, dict) else {}
    script_name = ""
    if isinstance(scripts, dict):
        if scripts.get("dev"):
            script_name = "dev"
        elif scripts.get("start"):
            script_name = "start"
    npm_exe = shutil.which("npm.cmd") or shutil.which("npm") or "npm"
    if script_name:
        command = [npm_exe, "run", script_name]
        script_text = str(scripts.get(script_name) or "").lower() if isinstance(scripts, dict) else ""
        if "vite" in script_text:
            command.extend(["--", "--host", "127.0.0.1", "--port", str(port), "--strictPort"])
        return command
    return [str(project_python_exe()), "-m", "http.server", str(port), "--bind", "127.0.0.1"]


def install_frontend_dependencies(project_path: Path) -> str:
    package_path = project_path / "package.json"
    if not package_path.exists() or (project_path / "node_modules").exists():
        return ""
    npm_exe = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm_exe:
        return "未找到 npm，无法安装前端依赖。"
    result = subprocess.run(
        [npm_exe, "install", "--no-audit", "--no-fund"],
        cwd=str(project_path),
        text=True,
        capture_output=True,
        timeout=120,
    )
    output = "\n".join(part for part in [result.stdout.strip(), result.stderr.strip()] if part)
    if result.returncode != 0:
        raise RuntimeError(f"npm install 失败：{output[-2000:]}")
    return f"前端依赖已安装。\n{output[-1200:]}"


def reset_agent_positions() -> None:
    for agent_id, agent in runtime.agents.items():
        agent.x, agent.y = default_home(agent_id)
        agent.activity = ""
        if agent.peer_feedback and agent.peer_feedback["state"] == "checking":
            agent.peer_feedback = None
        agent.current_task_id = None
        if agent.status == AgentStatus.WORKING:
            agent.status = AgentStatus.IDLE


def record_generated_code_for_task(
    task_id: str, agent_id: str | None = None, suffix: str = "", *, context: str = "", phase: str = "",
    decision: str = "", alternative=None,
) -> Dict[str, Any]:
    task = runtime.tasks[task_id]
    owner_id = agent_id or task.owner_id
    agent = runtime.agents[owner_id]
    target_key = target_key_for_agent(owner_id, task.title)
    step = phase or suffix or owner_id
    template_id = f"{task_id}_{suffix}" if suffix else task_id

    if phase:
        context += bundles.instructions(owner_id, target_key)

    # Keep offline artifacts visible, but reject them for team delivery.
    result = generate_agent_code(
        agent_id=owner_id,
        task_id=task_id,
        title=task.title,
        target_key=target_key,
        fallback=lambda: generated_code_text(template_id, task.title, owner_id),
        step=step,
        context=context + decision,
    )
    code_text = result["code"]
    source = result["source"]

    def validate(key, body):
        if not phase:
            return validate_generated_code(key, body)
        checked = bundles.unpack(owner_id, key, body)
        if checked["ok"] and owner_id == "reviewer" and task.review_policy:
            error = task.review_policy.check(checked["files"][key])
            if error:
                return {"ok": False, "reason": error}
        return checked

    validation = validate(target_key, code_text)
    reason = ""
    if phase and source == "fallback":
        validation = {"ok": False, "reason": "模型未返回完整结果，模板不能作为交付。"}
    if not validation["ok"] and source in {"llm", "cache"} and phase:
        reason = validation["reason"]
        store.record_task_log(task_id, owner_id, agent.role, "quality_retry", target_key, reason)
        retry = decision if not alternative else (
            "\n上版校验失败，换用：" + alternative.action + "。核对：" + alternative.check
        )
        revised = generate_agent_code(
            agent_id=owner_id, task_id=task_id, title=task.title, target_key=target_key,
            fallback=lambda: "", step=step + ":quality",
            context=context + retry + "\n校验失败：" + reason + "\n修正上版并输出完整文件：\n" + code_text[:24000],
        )
        result["attempts"] += revised["attempts"]
        if revised["source"] != "fallback":
            code_text, source = revised["code"], revised["source"]
            validation = validate(target_key, code_text)
    status = "validated" if validation["ok"] else "rejected"
    source_label = {"llm": "LLM 生成", "cache": "幂等缓存复用", "fallback": "模板兜底"}.get(source, source)
    explanation = (
        f"{agent.name} 根据任务《{task.title}》产出（来源：{source_label}，"
        f"尝试 {result['attempts']} 次）。校验：{validation['reason']}"
    )
    if result.get("error"):
        explanation += " 模型请求未完成，请检查连接、输出长度或额度。"
    store.record_task_log(
        task_id,
        owner_id,
        agent.role,
        "artifact_validation",
        target_key,
        f"[{source}] {validation['reason']}",
        status="ok" if validation["ok"] else "failed",
    )
    if phase and validation["ok"]:
        rows = store.record_bundle(task_id, owner_id, validation["files"], explanation)
        primary = next(row for row in rows if row["target_key"] == target_key)
        return {**primary, "source": source, "members": rows, "retry_reason": reason}
    artifact = store.record_code_artifact(
        task_id, owner_id, target_key, code_text, explanation, status=status
    )
    return {**artifact, "source": source, "retry_reason": reason, "quality_error": validation["reason"] if not validation["ok"] else ""}


async def create_inbound_task(inbound: InboundTask) -> Dict[str, Any]:
    if not inbound.title:
        raise HTTPException(status_code=400, detail="Inbound message content is required.")
    if inbound.owner_id not in runtime.agents:
        raise HTTPException(status_code=400, detail=f"Unknown owner_id: {inbound.owner_id}")

    x, y = next_station(inbound.owner_id)
    task = runtime.add_task(
        inbound.title,
        inbound.owner_id,
        x,
        y,
        source=inbound.source,
        conversation_id=inbound.conversation_id,
        sender_id=inbound.sender_id,
    )
    issue = store.create_issue(
        title=inbound.title,
        source=inbound.source,
        conversation_id=inbound.conversation_id,
        sender_id=inbound.sender_id,
        task_id=task.id,
        external_id=str(inbound.raw.get("message_id") or inbound.raw.get("event_id") or "") or None,
    )
    enqueue_issue_notice(issue, "issue_created")
    store.record_task_log(
        task.id,
        inbound.owner_id,
        runtime.agents[inbound.owner_id].role,
        "inbound_task_created",
        inbound.title,
        inbound.source,
    )
    await broadcast({"kind": "snapshot", "data": runtime.snapshot()})
    schedule_auto_dispatch("inbound_task_created")
    return {"task": task.to_dict(), "issue": issue}


async def handle_feishu_bot_message(payload: Dict[str, Any], *, local: bool = False) -> Dict[str, Any]:
    context = feishu_message_context(payload)
    context["local"] = local
    text = str(context.get("text") or "").strip()
    command = parse_bot_command(text)
    store.record_bot_message(
        connector="local" if local else "feishu",
        direction="inbound",
        text=text,
        conversation_id=context.get("conversation_id"),
        sender_id=context.get("sender_id"),
        command=command.name,
    )

    if command.name == "help":
        reply = "QuantumFlow 已在线。\n可用命令：\n/issue 任务名 - 创建任务并进入队列\n/code 开发需求 - 创建自动编码任务\n/status - 查看最近 Issue\n/help - 查看帮助"
        reply_record = send_bot_reply(context, reply, "bot_help")
        return {"ok": True, "command": command.name, "reply": reply_record, "snapshot": runtime_snapshot()}

    if command.name == "status":
        issues = store.recent_issues(limit=5)
        if issues:
            lines = [f"#{item['id']} {item['title']} [{item['status']}]" for item in issues]
            reply = "最近 Issue：\n" + "\n".join(lines)
        else:
            reply = "当前还没有 Issue。发送 /issue 任务名 可以创建一个。"
        reply_record = send_bot_reply(context, reply, "bot_status")
        return {"ok": True, "command": command.name, "reply": reply_record, "snapshot": runtime_snapshot()}

    if command.name == "issue":
        title = command.argument.strip()
        if not title:
            reply_record = send_bot_reply(context, "请按格式发送：/issue 任务名", "bot_error")
            return {
                "ok": False,
                "command": command.name,
                "reply": reply_record,
                "snapshot": runtime_snapshot(),
            }
        inbound = normalize_feishu_message(payload)
        inbound.title = title
        created = await create_inbound_task(inbound)
        issue = created["issue"]
        reply = f"已创建 Issue #{issue['id']}：{issue['title']}，正在进入 QuantumFlow 队列。"
        reply_record = send_bot_reply(context, reply, "bot_issue_created")
        return {
            "ok": True,
            "command": command.name,
            "issue": issue,
            "reply": reply_record,
            "snapshot": runtime_snapshot(),
        }

    if command.name == "code":
        title = command.argument.strip()
        if not title:
            reply_record = send_bot_reply(context, "请按格式发送：/code 你要开发的功能", "bot_error")
            return {
                "ok": False,
                "command": command.name,
                "reply": reply_record,
                "snapshot": runtime_snapshot(),
            }
        owner_id = choose_code_owner(title)
        inbound = normalize_feishu_message(payload_from_context(context, f"/issue {title}"))
        inbound.title = title
        inbound.owner_id = owner_id
        created = await create_inbound_task(inbound)
        issue = created["issue"]
        agent = runtime.agents[owner_id]
        store.record_task_log(
            created["task"]["id"],
            owner_id,
            agent.role,
            "auto_code_requested",
            title,
            f"lead={agent.name}; split_files=frontend/backend/tester/reviewer",
        )
        reply = (
            f"已创建协同编码任务 #{issue['id']}：{title}。"
            f"{agent.name} 作为主责沟通对象，Master 会拆给前端、后端、测试和 Reviewer，分别写入自己的项目文件。"
        )
        reply_record = send_bot_reply(context, reply, "bot_code_created")
        return {
            "ok": True,
            "command": command.name,
            "issue": issue,
            "owner_id": owner_id,
            "reply": reply_record,
            "snapshot": runtime_snapshot(),
        }

    if command.name == "chat":
        reply = "收到。现在我可以接收任务；如果要创建任务，请发送：/issue 任务名"
    elif command.name == "empty":
        reply = "收到空消息。发送 /help 可以查看 QuantumFlow 命令。"
    else:
        reply = f"暂不支持命令 /{command.name}。发送 /help 查看可用命令。"
    reply_record = send_bot_reply(context, reply, "bot_reply")
    return {"ok": True, "command": command.name, "reply": reply_record, "snapshot": runtime_snapshot()}


def send_bot_reply(context: Dict[str, Any], text: str, event_type: str) -> Dict[str, Any]:
    store.record_bot_message(
        connector="local" if context.get("local") else "feishu",
        direction="outbound",
        text=text,
        conversation_id=context.get("conversation_id"),
        sender_id=context.get("sender_id"),
        command=event_type,
        status="local" if context.get("local") else "queued",
    )
    if context.get("local"):
        return {"status": "local", "payload": {"text": text}}
    message = store.enqueue_connector_message(
        connector="feishu",
        conversation_id=context.get("conversation_id"),
        recipient_id=context.get("sender_id"),
        event_type=event_type,
        payload={"text": text, "title": "QuantumFlow Bot"},
    )
    send_result = send_connector_message(message)
    status = "sent" if send_result.get("ok") else "failed"
    return store.mark_outbox_sent(int(message["id"]), status=status, result=send_result) or message


def payload_from_context(context: Dict[str, Any], text: str) -> Dict[str, Any]:
    return {
        "event": {
            "message": {
                "content": {"text": text},
                "chat_id": context.get("conversation_id"),
                "message_id": context.get("message_id"),
            },
            "sender": {"sender_id": context.get("sender_id")},
        }
    }


async def broadcast(payload: Dict[str, Any]) -> None:
    if payload.get("kind") == "snapshot":
        store.save(payload["data"])

    stale: List[WebSocket] = []
    for client in clients:
        try:
            await client.send_json(payload)
        except RuntimeError:
            stale.append(client)
        except WebSocketDisconnect:
            stale.append(client)
    for client in stale:
        if client in clients:
            clients.remove(client)


def enqueue_issue_notice(issue: Dict[str, Any], event_type: str) -> Dict[str, Any]:
    connector = issue.get("source") or "generic_app"
    payload = {
        "event_type": event_type,
        "issue_id": issue["id"],
        "task_id": issue.get("task_id"),
        "title": issue["title"],
        "status": issue["status"],
        "text": build_issue_notice_text(issue, event_type),
    }
    return store.enqueue_connector_message(
        connector=connector,
        event_type=event_type,
        payload=payload,
        conversation_id=issue.get("conversation_id"),
        recipient_id=issue.get("sender_id"),
    )


def build_issue_notice_text(issue: Dict[str, Any], event_type: str) -> str:
    prefix = {
        "issue_created": "已创建 Issue",
        "issue_status_changed": "Issue 状态已更新",
        "agent_dispatch": "Issue 已进入 Agent 执行",
        "agent_done": "Issue 已完成",
        "agent_blocked": "Issue 执行异常",
    }.get(event_type, "Issue 更新")
    return f"{prefix}：#{issue['id']} {issue['title']}（{issue['status']}）"


async def execute_collaborative_dev_task(task: Any) -> None:
    await run_team(
        task,
        is_current=lambda: runtime.tasks.get(task.id) is task,
        broadcast=broadcast,
        build_project_delivery=build_project_delivery,
        enqueue_issue_notice=enqueue_issue_notice,
        record_generated_code_for_task=record_generated_code_for_task,
        reset_agent_positions=reset_agent_positions,
        runtime=runtime,
        runtime_snapshot=runtime_snapshot,
        store=store,
    )


# Register feature routes before the SPA catch-all.
pages.register(app, ROOT=ROOT, WEB_ROOT=WEB_ROOT, no_cache_file=no_cache_file)
accounts.register(app, broadcast=broadcast, store=store)
tools.register(
    app,
    ROOT=ROOT,
    get_runtime=lambda: runtime,
    runtime_policy=runtime_policy,
    runtime_runner=runtime_runner,
    store=store,
    tool_registry=tool_registry,
    vision_engine=vision_engine,
)
collaboration.register(
    app,
    broadcast=broadcast,
    current_public_tunnel=current_public_tunnel,
    enqueue_issue_notice=enqueue_issue_notice,
    get_runtime=lambda: runtime,
    lan_ip_candidates=lan_ip_candidates,
    online_collaborators=online_collaborators,
    peer_sessions=peer_sessions,
    runtime_snapshot=runtime_snapshot,
    schedule_auto_dispatch=schedule_auto_dispatch,
    store=store,
    virtual_network_snapshot=virtual_network_snapshot,
)
repositories.register(
    app,
    GENERATED_REPOS_ROOT=GENERATED_REPOS_ROOT,
    INTERNAL_REPO_EXCLUDED_DIRS=INTERNAL_REPO_EXCLUDED_DIRS,
    INTERNAL_REPO_TEXT_EXTENSIONS=INTERNAL_REPO_TEXT_EXTENSIONS,
    INTERNAL_REPO_TEXT_NAMES=INTERNAL_REPO_TEXT_NAMES,
    ROOT=ROOT,
    broadcast=broadcast,
    get_runtime=lambda: runtime,
    register_imported_project_delivery=register_imported_project_delivery,
    runtime_snapshot=runtime_snapshot,
    store=store,
)
assistant.register(
    app,
    index_project_for_codex=index_project_for_codex,
    learn_codex_memory=learn_codex_memory,
    seed_codex_foundation_memory=seed_codex_foundation_memory,
    store=store,
)
deliveries.register(
    app,
    broadcast=broadcast,
    delivery_runtime_processes=delivery_runtime_processes,
    frontend_project_command=frontend_project_command,
    get_runtime=lambda: runtime,
    install_frontend_dependencies=install_frontend_dependencies,
    project_delivery_port=project_delivery_port,
    project_delivery_runtime_state=project_delivery_runtime_state,
    project_python_exe=project_python_exe,
    verify_delivery=verify_delivery,
    runtime_snapshot=runtime_snapshot,
    schedule_auto_dispatch=schedule_auto_dispatch,
    store=store,
    sync_project_data_to_database=sync_project_data_to_database,
)
integrations.register(
    app,
    create_inbound_task=create_inbound_task,
    handle_feishu_bot_message=handle_feishu_bot_message,
    runtime_snapshot=runtime_snapshot,
    store=store,
)
tasks.register(
    app,
    broadcast=broadcast,
    get_runtime=lambda: runtime,
    runtime_snapshot=runtime_snapshot,
    schedule_auto_dispatch=schedule_auto_dispatch,
    store=store,
)
patches.register(
    app,
    broadcast=broadcast,
    get_runtime=lambda: runtime,
    patch_candidates=patch_candidates,
    runtime_snapshot=runtime_snapshot,
    store=store,
)


@app.get("/{route_path:path}")
async def spa_fallback(route_path: str) -> FileResponse:
    if route_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not Found")
    return no_cache_file(WEB_ROOT / "index.html")
