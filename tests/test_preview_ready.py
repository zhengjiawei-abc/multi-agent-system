"""Delivery readiness tests: local HTTP only, never launch a user project."""
import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from threading import Thread
from unittest.mock import Mock, AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from qflow_app.api import deliveries
from quantumflow_core.verifier import VerificationStep


@pytest.fixture
def preview(tmp_path, monkeypatch):
    responses = {"/": 200, "/api/health": 200}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(responses.get(self.path, 404))
            self.send_header("Content-Type", "text/html" if self.path == "/" else "application/json")
            self.end_headers()
            self.wfile.write(b"<html>ready</html>" if self.path == "/" else b"{}")

        def log_message(self, *args):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=http.serve_forever, daemon=True)
    thread.start()
    app = FastAPI()
    processes = {}
    monkeypatch.setattr(server, "delivery_runtime_processes", processes)
    store = Mock()
    item = dict(id=1, project_path=str(tmp_path), last_test_status="passed", status="ready")
    store.get_project_delivery.return_value = item
    store.update_project_delivery_test.return_value = item
    proc = Mock()
    proc.poll.return_value = None
    launch = Mock(return_value=proc)
    monkeypatch.setattr(deliveries.subprocess, "Popen", launch)
    monkeypatch.setattr(deliveries, "START_ATTEMPTS", 2, raising=False)
    deliveries.register(app, broadcast=AsyncMock(), delivery_runtime_processes=processes,
        frontend_project_command=Mock(), get_runtime=Mock(), install_frontend_dependencies=Mock(),
        project_delivery_port=lambda _: http.server_port,
        project_delivery_runtime_state=server.project_delivery_runtime_state,
        project_python_exe=lambda: sys.executable, verify_delivery=Mock(), runtime_snapshot=lambda: {},
        schedule_auto_dispatch=Mock(), store=store, sync_project_data_to_database=Mock())
    try:
        with TestClient(app) as client:
            yield lambda: client.post("/api/project-deliveries/1/run").json(), responses, launch, store
    finally:
        http.shutdown()
        http.server_close()
        thread.join()


def test_recheck_existing_preview_and_preserve_validation(preview):
    run, responses, launch, store = preview
    assert run()["ok"]
    responses["/"] = 404
    result = run()
    assert not result["ok"] and not result.get("url")
    assert not server.project_delivery_runtime_state(1).get("runtime_url")
    store.update_project_delivery_test.assert_not_called()
    responses["/"] = 200
    assert run()["ok"]
    launch.assert_called_once()


def test_health_alone_is_not_a_preview(preview):
    run, responses, launch, store = preview
    responses["/"] = 404
    result = run()
    assert not result["ok"] and "404" in result["output"]
    assert not server.project_delivery_runtime_state(1).get("runtime_url")
    store.update_project_delivery_test.assert_not_called()


def test_waiting_process_not_published(monkeypatch):
    process = Mock()
    process.poll.return_value = None
    monkeypatch.setattr(server, "delivery_runtime_processes", {1: {
        "process": process, "url": "http://127.0.0.1:1234", "status": "starting"}})
    state = server.project_delivery_runtime_state(1)
    assert state["runtime_status"] == "starting" and not state.get("runtime_url")


def test_actionable_feedback_keeps_reason_without_stdout():
    feedback = server.repair_feedback([VerificationStep("browser.flow", "failed", reason="首页不可用")])
    assert feedback["repair_owner"] == "frontend"
    assert "首页不可用" in feedback["repair_evidence"]
    assert not server.repair_feedback([VerificationStep("browser.flow", "blocked", reason="缺少 Electron")])
    assert not server.repair_feedback([VerificationStep("node.install", "failed", reason="offline")])
    issue = VerificationStep("python.pytest", "failed", reason="assertion", output="expected 201")
    feedback = server.repair_feedback([issue])
    assert feedback["repair_owner"] == "backend"
    assert all(s in feedback["repair_evidence"] for s in ("assertion", "expected 201"))


def test_homepage_does_not_replace_health_check(preview):
    run, responses, _, _ = preview
    responses["/api/health"] = 503
    result = run()
    assert not result["ok"] and "503" in result["output"]
