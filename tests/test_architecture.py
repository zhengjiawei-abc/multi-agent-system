"""Composition and boundary tests. Use temporary storage for writes."""
import asyncio
from contextlib import closing
import re
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server
from connectors import InboundTask
from qflow_app.projects.scaffold import business_project_files, generated_code_text
from qflow_app.projects.spec import target_key_for_agent


def test_module_assets_are_served_as_modules():
    with closing(TestClient(server.app)) as client:
        page = client.get("/war-room")
        assert 'type="module" src="/app.js' in page.text
        scripts = ["/app.js"]
        visited = set()
        while scripts:
            path = scripts.pop()
            if path in visited:
                continue
            response = client.get(path)
            assert response.status_code == 200 and "javascript" in response.headers["content-type"], path
            visited.add(path)
            for ref in re.findall(r'^import .*? from "([^"]+)";', response.text, re.M):
                scripts.append(ref.replace("./", "/static/features/", 1))
        assert {"/static/features/trace.js", "/static/features/agents.js"} <= visited
        css = client.get("/styles.css").text
        for style in re.findall(r'@import url\("([^"]+)"\);', css):
            assert "text/css" in client.get(style).headers["content-type"]
        assert client.get("/api/not-a-real-route").status_code == 404


def test_inbound_creates_one_linked_issue(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "runtime", server.default_runtime())
    monkeypatch.setattr(server, "store", server.SnapshotStore(tmp_path / "inbound.db"))
    monkeypatch.setattr(server, "schedule_auto_dispatch", Mock())
    monkeypatch.setattr(server, "broadcast", AsyncMock())
    result = asyncio.run(server.create_inbound_task(InboundTask("generic_app", "test inbound")))
    assert result["issue"]["task_id"] == result["task"]["id"]
    assert len(server.runtime.tasks) == 1
    assert len(server.store.recent_issues()) == 1
    server.schedule_auto_dispatch.assert_called_once()


def test_active_queue_cannot_be_cleared(monkeypatch):
    runtime = server.default_runtime()
    monkeypatch.setattr(server, "runtime", runtime)
    task = runtime.add_task("keep", "master", 0, 0)
    runtime.dispatch_next()
    # No lifespan: the scheduler must not consume the fixture.
    client = TestClient(server.app)
    assert client.post("/api/tasks/clear").status_code == 409
    assert task.id in runtime.tasks
    client.close()


def test_role_targets_match_scaffolds():
    for title in ("demo", "图书管理系统", "图书管理系统 Vue3 纯前端"):
        files = business_project_files(title, "task-000")
        for role in ("master", "frontend", "backend", "tester", "reviewer"):
            path = target_key_for_agent(role, title).removeprefix("project/")
            assert path in files
            assert generated_code_text("task-000", title, role).strip()



def test_workspace_controls_and_routes():
    page = (Path(__file__).resolve().parents[1] / "quantumflow-mvp/index.html").read_text("utf8")
    ids = re.findall(r'\sid="([^"]+)"', page)
    assert len(ids) == len(set(ids))
    assert not {"manualCodeEditor", "llmPluginPanel"}.intersection(ids)
    assert not {"/api/code-artifacts/manual", "/api/llm/complete"}.intersection(
        route.path for route in server.app.routes
    )


def test_room_task_membership_and_history(tmp_path):
    from fastapi import FastAPI
    from qflow_app.api import accounts, tasks

    app = FastAPI()
    store = server.SnapshotStore(tmp_path / "rooms.db")
    runtime = server.default_runtime()
    schedule = Mock()
    accounts.register(app, broadcast=AsyncMock(), store=store)
    tasks.register(app, broadcast=AsyncMock(), store=store, get_runtime=lambda: runtime,
                   runtime_snapshot=runtime.snapshot, schedule_auto_dispatch=schedule)
    for name in ("creator", "visitor"):
        user = store.create_user(name, name, "unused")
        store.create_session(name, user["id"], "2099-01-01T00:00:00")
    owner = {"Authorization": "Bearer creator"}
    other = {"Authorization": "Bearer visitor"}
    with TestClient(app) as client:
        url = "/api/projects/rooms"
        payload = {"name": "Room A"}
        assert client.post(url, json=payload).status_code == 401
        room = client.post(url, json=payload, headers=owner).json()
        assert room["member_count"] == 1
        assert client.post(url, json=payload, headers=owner).status_code == 409
        invalid = {"title": "bad", "review_policy": {"name": "A", "rules": ["", ""]}}
        assert client.post("/api/tasks", json=invalid, headers=owner).status_code == 422
        task = {"title": "work", "room_id": room["id"],
                "review_policy": {"name": "Alice", "rules": ["money in cents"]}}
        assert client.post("/api/tasks", json=task).status_code == 401
        assert client.post("/api/tasks", json=task, headers=other).status_code == 403
        schedule.assert_not_called()
        response = client.post("/api/tasks", json=task, headers=owner)
        key = response.json()["created_task_id"]
        schedule.assert_called_once()
        row = next(t for t in response.json()["tasks"] if t["id"] == key)
        assert row["conversation_id"] == f"room:{room['id']}"
        assert row["review_profile"]["name"] == "Alice"
        assert "money in cents" not in str(row)
        assert runtime.tasks[key].review_policy.rules == ("money in cents",)
        store.save({"queue": {"archived_recent": [dict(row, status="done")]}, "traces": {key: []}})
        assert store.recent_runs()[0]["conversation_id"] == row["conversation_id"]
        assert store.recent_runs()[0]["review_profile"] == row["review_profile"]
