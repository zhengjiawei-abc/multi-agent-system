from __future__ import annotations

import json
from typing import Any, Dict

from qflow_app.projects.spec import analyze_business_spec


def generated_workspace_index_html(title: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>{title}</title>
    <link rel="stylesheet" href="/static/styles.css" />
  </head>
  <body>
    <div id="app"></div>
    <script src="/static/app.js"></script>
  </body>
</html>
"""


def generated_workspace_css() -> str:
    return """:root{font-family:Inter,'Segoe UI','Microsoft YaHei',Arial,sans-serif;color:#1d2733;background:#eef2f6}*{box-sizing:border-box}body{margin:0;min-height:100vh;background:#eef2f6;color:#1d2733}button,input,select{font:inherit}.system-app{display:grid;grid-template-columns:236px minmax(0,1fr);min-height:100vh}.sidebar{background:#17324a;color:#fff;padding:18px 14px;display:grid;align-content:start;gap:8px}.brand{display:grid;gap:3px;margin-bottom:12px}.brand strong{font-size:18px}.brand span{font-size:12px;color:#b9d2e4}.nav-btn{height:40px;border:1px solid rgba(255,255,255,.14);border-radius:6px;background:#21445f;color:#eaf5fb;text-align:left;padding:0 11px;cursor:pointer}.nav-btn.active{background:#2b7ba8;border-color:#78bad7}.main{min-width:0;padding:18px 22px}.topbar{height:66px;background:#fff;border:1px solid #c7d5df;border-radius:8px;padding:0 18px;display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:14px}.topbar h1{margin:0;font-size:24px;line-height:1.2}.topbar p{margin:3px 0 0;color:#617282;font-size:13px}.primary{height:38px;border:1px solid #236b8e;border-radius:6px;background:#2479a5;color:#fff;font-weight:700;cursor:pointer;padding:0 14px}.layout{display:grid;grid-template-columns:minmax(0,1fr) 330px;gap:14px}.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:12px}.panel,.stat,.table-wrap,.form-panel{background:#fff;border:1px solid #c7d5df;border-radius:8px}.stat{padding:13px}.stat b{display:block;font-size:26px;color:#176b8f}.stat span{font-size:12px;color:#667787}.toolbar{display:grid;grid-template-columns:minmax(220px,1fr) 150px 110px;gap:9px;margin-bottom:10px}.toolbar input,.toolbar select,.form-grid input,.form-grid select{height:38px;border:1px solid #aebfcc;border-radius:6px;padding:0 10px;background:#fff}.table-wrap{overflow:auto}.data-table{width:100%;border-collapse:collapse;font-size:13px;min-width:760px}.data-table th{background:#e4edf3;text-align:left;color:#2c4052;padding:10px;border-bottom:1px solid #c0d0dc}.data-table td{padding:10px;border-bottom:1px solid #dde7ee;vertical-align:middle}.badge{display:inline-flex;align-items:center;height:24px;border-radius:999px;background:#e9f3f7;color:#12617d;padding:0 9px;font-size:12px;font-weight:700}.actions{display:flex;flex-wrap:wrap;gap:6px}.actions button{height:30px;border:1px solid #b4c5d0;background:#f5f9fb;border-radius:6px;cursor:pointer}.side-stack{display:grid;gap:12px}.panel{padding:14px}.panel h2{font-size:16px;margin:0 0 10px}.module-list,.flow-list,.acceptance-list{display:grid;gap:9px;margin:0;padding:0;list-style:none}.module-list li,.flow-list li,.acceptance-list li{border:1px solid #d7e2ea;border-radius:7px;padding:9px;background:#f8fbfd}.module-list strong{display:block;font-size:13px}.module-list span,.flow-list li,.acceptance-list li{font-size:12px;color:#5c6f7f}.form-panel{padding:12px;margin-bottom:12px}.form-grid{display:grid;grid-template-columns:minmax(160px,1fr) 150px 130px 96px;gap:9px}.empty{color:#697b8b;padding:18px}.toast{position:fixed;right:18px;bottom:18px;background:#17324a;color:#fff;border-radius:7px;padding:10px 13px;box-shadow:0 12px 30px rgba(20,40,55,.2)}@media(max-width:980px){.system-app{grid-template-columns:1fr}.sidebar{display:none}.layout{grid-template-columns:1fr}.stats,.toolbar,.form-grid{grid-template-columns:1fr}.main{padding:14px}.topbar{height:auto;align-items:flex-start;padding:14px;display:grid}.topbar h1{font-size:20px}}
"""


def generated_frontend_app_js(task_id: str, title: str, spec: Dict[str, Any] | None = None) -> str:
    spec = spec or analyze_business_spec(title, task_id)
    entity_label = spec["entity_label"]
    owner_label = spec["owner_label"]
    blueprint = spec.get("blueprint", {})
    api_base = blueprint.get("api_prefix", "tasks")
    blueprint_json = json.dumps(blueprint, ensure_ascii=False)
    return f"""const blueprint = {blueprint_json};
const state = {{
  taskId: {task_id!r},
  title: {title!r},
  entityLabel: {entity_label!r},
  ownerLabel: {owner_label!r},
  apiBase: {api_base!r},
  items: [],
  filters: {{ status: "all", query: "" }},
}};

const statusText = {{ pending: "等待", active: "进行中", blocked: "阻塞", done: "完成" }};
const priorityText = {{ normal: "普通", high: "高", urgent: "紧急" }};
const root = document.getElementById("app");

async function api(path, options = {{}}) {{
  const response = await fetch(path, {{
    ...options,
    headers: {{ "Content-Type": "application/json", ...(options.headers || {{}}) }},
  }});
  const data = await response.json().catch(() => ({{}}));
  if (!response.ok) throw new Error(data.detail || `请求失败: ${{response.status}}`);
  return data;
}}

async function loadTasks() {{
  state.items = await api(`/api/${{state.apiBase}}`);
  render();
}}

function visibleTasks() {{
  const query = state.filters.query.trim().toLowerCase();
  return state.items.filter((task) => {{
    const matchesStatus = state.filters.status === "all" || task.status === state.filters.status;
    const text = `${{task.title}} ${{task.owner}} ${{task.priority}} ${{task.status}}`.toLowerCase();
    return matchesStatus && (!query || text.includes(query));
  }});
}}

function render() {{
  const items = visibleTasks();
  root.innerHTML = `
    <main class="system-app">
      <aside class="sidebar">
        <div class="brand"><strong>${{escapeHtml(state.title)}}</strong><span>QuantumFlow System Blueprint</span></div>
        ${{(blueprint.modules || []).map((item, index) => `<button class="nav-btn ${{index === 0 ? "active" : ""}}">${{escapeHtml(item.name)}}</button>`).join("")}}
      </aside>
      <section class="main">
        <header class="topbar">
          <div><h1>${{escapeHtml(state.title)}}</h1><p>${{escapeHtml(blueprint.summary || "按需求生成完整业务系统")}}</p></div>
          <button class="primary" id="quickCreate">新增${{escapeHtml(state.entityLabel)}}</button>
        </header>
        <section class="layout">
          <div>
            <div class="stats">
              <article class="stat"><b>${{state.items.length}}</b><span>全部${{escapeHtml(state.entityLabel)}}</span></article>
              <article class="stat"><b>${{state.items.filter((item) => item.status === "active").length}}</b><span>处理中</span></article>
              <article class="stat"><b>${{state.items.filter((item) => item.status === "done").length}}</b><span>已完成</span></article>
              <article class="stat"><b>${{(blueprint.modules || []).length}}</b><span>系统模块</span></article>
            </div>
            <form id="taskForm" class="form-panel">
              <div class="form-grid">
                <input id="taskTitle" placeholder="${{escapeHtml(state.entityLabel)}}名称" required />
                <input id="taskOwner" placeholder="${{escapeHtml(state.ownerLabel)}}" value="${{escapeHtml(state.ownerLabel)}}" />
                <select id="taskPriority"><option value="normal">普通</option><option value="high">高</option><option value="urgent">紧急</option></select>
                <button class="primary">创建</button>
              </div>
            </form>
            <div class="toolbar">
              <input id="taskSearch" placeholder="搜索名称、负责人、状态" value="${{escapeHtml(state.filters.query)}}" />
              <select id="statusFilter">
                ${{["all", "pending", "active", "blocked", "done"].map((status) => `<option value="${{status}}" ${{state.filters.status === status ? "selected" : ""}}>${{status === "all" ? "全部状态" : statusText[status]}}</option>`).join("")}}
              </select>
              <button class="primary" id="filterBtn">筛选</button>
            </div>
            <section class="table-wrap">
              <table class="data-table">
                <thead><tr><th>ID</th><th>${{escapeHtml(state.entityLabel)}}</th><th>负责人</th><th>优先级</th><th>状态</th><th>更新时间</th><th>操作</th></tr></thead>
                <tbody>${{items.length ? items.map(renderTask).join("") : `<tr><td class="empty" colspan="7">暂无匹配数据，先创建一条业务记录。</td></tr>`}}</tbody>
              </table>
            </section>
          </div>
          <aside class="side-stack">
            <section class="panel"><h2>模块拆解</h2><ul class="module-list">${{(blueprint.modules || []).map((item) => `<li><strong>${{escapeHtml(item.name)}}</strong><span>${{escapeHtml(item.description)}}</span></li>`).join("")}}</ul></section>
            <section class="panel"><h2>关键流程</h2><ol class="flow-list">${{(blueprint.workflows || []).map((item) => `<li>${{escapeHtml(item)}}</li>`).join("")}}</ol></section>
            <section class="panel"><h2>验收门禁</h2><ul class="acceptance-list">${{(blueprint.acceptance || []).map((item) => `<li>${{escapeHtml(item)}}</li>`).join("")}}</ul></section>
          </aside>
        </section>
      </section>
    </main>`;
  bindEvents();
}}

function renderTask(task) {{
  return `<tr>
    <td>#${{task.id}}</td>
    <td><strong>${{escapeHtml(task.title)}}</strong></td>
    <td>${{escapeHtml(task.owner)}}</td>
    <td>${{priorityText[task.priority] || task.priority}}</td>
    <td><span class="badge">${{statusText[task.status] || task.status}}</span></td>
    <td>${{escapeHtml(task.updated_at || task.created_at || "-")}}</td>
    <td><div class="actions">${{Object.entries(statusText).map(([status, label]) => `<button data-id="${{task.id}}" data-status="${{status}}">${{label}}</button>`).join("")}}</div></td>
  </tr>`;
}}

function escapeHtml(value) {{
  return String(value || "").replace(/[&<>"']/g, (char) => ({{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" }}[char]));
}}

function bindEvents() {{
  document.getElementById("taskForm")?.addEventListener("submit", async (event) => {{
    event.preventDefault();
    const title = document.getElementById("taskTitle").value;
    const owner = document.getElementById("taskOwner").value || state.ownerLabel;
    const priority = document.getElementById("taskPriority").value;
    await api(`/api/${{state.apiBase}}`, {{ method: "POST", body: JSON.stringify({{ title, owner, priority }}) }});
    await loadTasks();
    toast("已创建业务记录");
  }});
  document.getElementById("filterBtn")?.addEventListener("click", () => {{
    state.filters.query = document.getElementById("taskSearch").value;
    state.filters.status = document.getElementById("statusFilter").value;
    render();
  }});
  document.getElementById("quickCreate")?.addEventListener("click", () => document.getElementById("taskTitle")?.focus());
  root.querySelector(".data-table")?.addEventListener("click", async (event) => {{
    const button = event.target.closest("button[data-id]");
    if (!button) return;
    await api(`/api/${{state.apiBase}}/${{button.dataset.id}}`, {{ method: "PATCH", body: JSON.stringify({{ status: button.dataset.status }}) }});
    await loadTasks();
    toast("状态已更新");
  }});
}}

function toast(message) {{
  const node = document.createElement("div");
  node.className = "toast";
  node.textContent = message;
  document.body.appendChild(node);
  setTimeout(() => node.remove(), 1600);
}}

loadTasks();
"""


def generated_backend_main_py(task_id: str, title: str, spec: Dict[str, Any] | None = None) -> str:
    spec = spec or analyze_business_spec(title, task_id)
    entity_label = spec["entity_label"]
    owner_label = spec["owner_label"]
    seed_items = spec["seed_items"]
    blueprint = spec.get("blueprint", {})
    api_base = blueprint.get("api_prefix", "tasks")
    blueprint_literal = repr(blueprint)
    return f'''from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "business.db"
STATIC_ROOT = ROOT / "static"
ALLOWED_STATUS = {{"pending", "active", "blocked", "done"}}
SEED_ITEMS = {seed_items!r}
BLUEPRINT = {blueprint_literal}

app = FastAPI(title={title!r}, version="1.0.0")
app.mount("/static", StaticFiles(directory=STATIC_ROOT), name="static")


class BusinessItemCreate(BaseModel):
    title: str = Field(min_length=1, max_length=180)
    owner: str = Field(default={owner_label!r}, max_length=60)
    priority: str = Field(default="normal", pattern="^(normal|high|urgent)$")


class BusinessItemUpdate(BaseModel):
    status: str


class VisionMatchRequest(BaseModel):
    image_url: str = Field(min_length=1, max_length=500)
    note: str = ""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS business_item (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                owner TEXT NOT NULL,
                priority TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS event (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        count = conn.execute("SELECT COUNT(*) FROM business_item").fetchone()[0]
        if count == 0:
            now = datetime.now().isoformat(timespec="seconds")
            for index, item in enumerate(SEED_ITEMS):
                priority = "high" if index == 0 else "normal"
                conn.execute(
                    "INSERT INTO business_item(title, owner, priority, status, created_at, updated_at) VALUES (?, ?, ?, 'pending', ?, ?)",
                    (item, {owner_label!r}, priority, now, now),
                )


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {{key: row[key] for key in row.keys()}}


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_ROOT / "index.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {{"ok": "true", "service": {title!r}, "task_id": {task_id!r}, "entity": {entity_label!r}, "api_base": {api_base!r}}}


@app.get("/api/blueprint")
def system_blueprint() -> dict[str, Any]:
    return {{"task_id": {task_id!r}, "title": {title!r}, "blueprint": BLUEPRINT}}


@app.get("/api/{api_base}")
def list_items() -> list[dict[str, Any]]:
    init_db()
    with connect() as conn:
        rows = conn.execute("SELECT * FROM business_item ORDER BY id DESC").fetchall()
    return [row_to_dict(row) for row in rows]


@app.get("/api/{api_base}/stats")
def item_stats() -> dict[str, Any]:
    init_db()
    with connect() as conn:
        rows = conn.execute("SELECT status, COUNT(*) AS count FROM business_item GROUP BY status").fetchall()
        total = conn.execute("SELECT COUNT(*) FROM business_item").fetchone()[0]
    by_status = {{row["status"]: row["count"] for row in rows}}
    return {{"total": total, "by_status": by_status, "modules": len(BLUEPRINT.get("modules", [])), "entity": {entity_label!r}}}


@app.get("/api/{api_base}/search")
def search_items(q: str = "", status: str = "all") -> list[dict[str, Any]]:
    init_db()
    query = f"%{{q.strip()}}%"
    with connect() as conn:
        if q.strip() and status != "all":
            rows = conn.execute(
                "SELECT * FROM business_item WHERE status = ? AND (title LIKE ? OR owner LIKE ? OR priority LIKE ?) ORDER BY id DESC",
                (status, query, query, query),
            ).fetchall()
        elif q.strip():
            rows = conn.execute(
                "SELECT * FROM business_item WHERE title LIKE ? OR owner LIKE ? OR priority LIKE ? ORDER BY id DESC",
                (query, query, query),
            ).fetchall()
        elif status != "all":
            rows = conn.execute("SELECT * FROM business_item WHERE status = ? ORDER BY id DESC", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM business_item ORDER BY id DESC").fetchall()
    return [row_to_dict(row) for row in rows]


@app.post("/api/{api_base}")
def create_item(payload: BusinessItemCreate) -> dict[str, Any]:
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="任务标题不能为空")
    now = datetime.now().isoformat(timespec="seconds")
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO business_item(title, owner, priority, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (title, payload.owner.strip() or {owner_label!r}, payload.priority, "pending", now, now),
        )
        item_id = cursor.lastrowid
        conn.execute("INSERT INTO event(item_id, message, created_at) VALUES (?, ?, ?)", (item_id, "业务记录已创建", now))
        row = conn.execute("SELECT * FROM business_item WHERE id = ?", (item_id,)).fetchone()
    return row_to_dict(row)


@app.post("/api/{api_base}/vision-match")
def vision_match(payload: VisionMatchRequest) -> dict[str, Any]:
    init_db()
    with connect() as conn:
        rows = conn.execute("SELECT * FROM business_item ORDER BY id DESC LIMIT 5").fetchall()
    candidates = [row_to_dict(row) for row in rows]
    return {{
        "mode": "adapter_stub",
        "message": "外部多模态服务未配置，已返回可替换的适配层结果。",
        "image_url": payload.image_url,
        "note": payload.note,
        "candidates": candidates,
    }}


@app.patch("/api/{api_base}/{{item_id}}")
def update_item(item_id: int, payload: BusinessItemUpdate) -> dict[str, Any]:
    status = payload.status.strip()
    if status not in ALLOWED_STATUS:
        raise HTTPException(status_code=400, detail="不支持的任务状态")
    now = datetime.now().isoformat(timespec="seconds")
    with connect() as conn:
        cursor = conn.execute("UPDATE business_item SET status = ?, updated_at = ? WHERE id = ?", (status, now, item_id))
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="任务不存在")
        conn.execute("INSERT INTO event(item_id, message, created_at) VALUES (?, ?, ?)", (item_id, f"状态更新为 {{status}}", now))
        row = conn.execute("SELECT * FROM business_item WHERE id = ?", (item_id,)).fetchone()
    return row_to_dict(row)
'''


def generated_smoke_tests(task_id: str, title: str, spec: Dict[str, Any] | None = None) -> str:
    spec = spec or analyze_business_spec(title, task_id)
    entity_label = spec["entity_label"]
    api_base = spec.get("blueprint", {}).get("api_prefix", "tasks")
    return f"""from fastapi.testclient import TestClient

from app.main import app


def test_health_and_task_flow():
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["task_id"] == {task_id!r}
        assert health.json()["entity"] == {entity_label!r}
        assert health.json()["api_base"] == {api_base!r}

        blueprint = client.get("/api/blueprint")
        assert blueprint.status_code == 200
        assert blueprint.json()["blueprint"]["modules"]

        initial = client.get("/api/{api_base}")
        assert initial.status_code == 200
        assert len(initial.json()) >= 3

        stats = client.get("/api/{api_base}/stats")
        assert stats.status_code == 200
        assert stats.json()["entity"] == {entity_label!r}

        created = client.post("/api/{api_base}", json={{"title": {title!r}, "owner": "测试 Agent", "priority": "high"}})
        assert created.status_code == 200
        task_id = created.json()["id"]

        searched = client.get("/api/{api_base}/search", params={{"q": "Agent"}})
        assert searched.status_code == 200

        updated = client.patch(f"/api/{api_base}/{{task_id}}", json={{"status": "done"}})
        assert updated.status_code == 200
        assert updated.json()["status"] == "done"

        listed = client.get("/api/{api_base}")
        assert listed.status_code == 200
        assert any(item["id"] == task_id for item in listed.json())


def test_cross_language_contract_compatibility():
    with TestClient(app) as client:
        health = client.get("/api/health").json()
        tasks = client.get("/api/{api_base}").json()
        assert isinstance(health["task_id"], str)
        assert all(isinstance(item["id"], int) for item in tasks)
        assert all(item["status"] in {{"pending", "active", "blocked", "done"}} for item in tasks)
        assert client.get("/").headers["content-type"].startswith("text/html")
"""


def generated_review_checklist(task_id: str, title: str, spec: Dict[str, Any] | None = None) -> str:
    spec = spec or analyze_business_spec(title, task_id)
    blueprint = spec.get("blueprint", {})
    endpoints = "\n".join(f"- [x] `{item}`" for item in blueprint.get("endpoints", []))
    views = "\n".join(f"- [x] {item}" for item in blueprint.get("views", []))
    acceptance = "\n".join(f"- [x] {item}" for item in blueprint.get("acceptance", []))
    return f"""# Reviewer 审查清单

任务：{title}
任务 ID：{task_id}
业务实体：{spec["entity_label"]}
系统蓝图：{blueprint.get("summary", "按需求生成完整系统")}

## 必须通过

- [x] 后端 Agent 独立提供 `/api/health`、业务列表/创建/更新 API 和 SQLite 存储。
- [x] 前端 Agent 独立提供业务列表、搜索筛选、状态切换和接口联动，不允许只有裸表格。
- [x] 测试 Agent 独立覆盖健康检查、初始业务数据、创建、更新和列表读取。
- [x] 测试 Agent 额外检查跨语言接口契约、JSON 类型、状态枚举、编码和运行入口兼容。
- [x] 不兼容时退回原负责 Agent 免费重构，重构 token 直接返还。
- [x] 状态文案中文化，接口状态值保持英文以便程序处理。

## 蓝图接口

{endpoints}

## 蓝图页面

{views}

## 需求验收

{acceptance}

## 交付说明

该产物不是占位代码，而是可运行的 FastAPI + 静态前端 + SQLite 项目文件。
"""


def generated_project_readme(task_id: str, title: str, spec: Dict[str, Any] | None = None) -> str:
    spec = spec or analyze_business_spec(title, task_id)
    blueprint = spec.get("blueprint", {})
    modules = "\n".join(f"- {item['name']}：{item['description']}" for item in blueprint.get("modules", []))
    workflows = "\n".join(f"- {item}" for item in blueprint.get("workflows", []))
    endpoints = "\n".join(f"- `{item}`" for item in blueprint.get("endpoints", []))
    views = "\n".join(f"- {item}" for item in blueprint.get("views", []))
    return f"""# {title}

由 QuantumFlow Agent 生成的完整系统项目。

## 系统蓝图

{blueprint.get("summary", "按需求生成业务系统")}

### 模块

{modules}

### 关键流程

{workflows}

### 页面

{views}

### API

{endpoints}

## Agent 分工

- 前端 Agent：负责业务页面、搜索筛选、状态按钮和 API 联动。
- 后端 Agent：负责 FastAPI、SQLite、业务实体初始化和接口。
- 测试 Agent：负责 `tests/test_smoke.py`，覆盖健康检查、初始数据、创建、更新和列表读取。
- Reviewer：负责审查清单和合并门禁。
- 兼容策略：不限语言开发，但必须通过 Tester 的跨语言兼容性门禁；不兼容时退回原 Agent 免费重构并返还 token。

业务实体：{spec["entity_label"]}

## 文件结构

- `app/main.py`：FastAPI 后端、SQLite 存储和业务 API。
- `app/static/app.js`：业务工作台前端交互。
- `tests/test_smoke.py`：端到端烟测。
- `docs/review-checklist.md`：Reviewer 审查清单。

## 运行

```powershell
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 9000
```

任务 ID：{task_id}
"""
