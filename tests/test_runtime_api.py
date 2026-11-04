from __future__ import annotations

import base64
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server


@pytest.fixture
def client():
    with TestClient(server.app) as test_client:
        yield test_client


def test_runtime_capabilities_exposes_tools_and_vision(client):
    response = client.get("/api/runtime/capabilities")
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert "vision" in data
    assert "llm" in data
    names = {tool["name"] for tool in data["tools"]}
    assert {"workspace.write", "command.run", "project.verify", "vision.detect", "vision.ocr"} <= names


def test_runtime_command_endpoint_executes_real_process(client):
    response = client.post(
        "/api/runtime/command",
        json={
            "command": [sys.executable, "-c", "print('api-runtime-ok')"],
            "agent_id": "tester",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert "api-runtime-ok" in data["data"]["output"]


def test_runtime_tool_endpoint_writes_inside_workspace(client):
    target = "generated_repos/_runtime_api_test/hello.txt"
    try:
        response = client.post(
            "/api/runtime/tools/execute",
            json={
                "name": "workspace.write",
                "arguments": {"path": target, "content": "hello-runtime"},
            },
        )
        assert response.status_code == 200
        assert response.json()["ok"] is True
        read_response = client.post(
            "/api/runtime/tools/execute",
            json={
                "name": "workspace.read",
                "arguments": {"path": target},
            },
        )
        assert read_response.json()["data"]["content"] == "hello-runtime"
    finally:
        path = server.ROOT / target
        if path.exists():
            path.unlink()


def test_runtime_asset_upload_accepts_base64_image(client):
    data = base64.b64encode(b"not-a-real-image").decode("ascii")
    response = client.post(
        "/api/runtime/assets/upload",
        json={"filename": "demo.png", "data_base64": data},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["path"].startswith("artifacts/uploads/")
    uploaded = server.ROOT / body["path"]
    try:
        assert uploaded.exists()
    finally:
        uploaded.unlink(missing_ok=True)
