import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import LLM
import server
from qflow_app.decisions import rank
from qflow_app.projects.bundles import unpack, parse_plan


def options():
    return json.dumps([
        {"name": branch, "variants": [
            {"action": branch + str(i), "check": "visible count",
             "coverage": i, "testability": 4, "risk": risk}
            for i in (2, 5)]}
        for branch, risk in (("slow", 4), ("simple", 1), ("unsafe", 5))
    ])


def test_prune_and_score():
    candidates = rank(options())
    assert candidates[0].action == "simple5"
    assert len(candidates) == 4
    with pytest.raises(ValueError):
        rank("[]")


@pytest.mark.parametrize("key", [
    "../x.py", "app/modules/../evil.py", "app/modules/con.py", "app/modules/__init__.py",
    "app/modules/NUL.py", "tests/test_x.py", "app/main.py", "app/modules/X.py", "C:/temp/a.py"
])
def test_reject_whole_bundle(key):
    raw = "@@file app/main.py\nx=1\n@@file app/modules/x.py\nok=1\n@@file " + key + "\nx=2"
    assert not unpack("backend", "project/app/main.py", raw)["ok"]


def test_old_modules_retired_but_replayable(tmp_path):
    store = server.SnapshotStore(tmp_path / "db")
    old = store.record_bundle("one", "backend", {"project/app/modules/gone.py": "x=1"}, "v1")
    store.record_bundle("one", "backend", {"project/app/main.py": "x=2"}, "v2")
    assert [r["code_text"] for r in store.code_artifacts_for_task("one")] == ["x=2"]
    assert store.artifact_by_id(old[0]["id"])["code_text"] == "x=1"


@pytest.mark.parametrize("steps", [
    [["eval", "1+1"], ["click", "a"]], [["contains", "body", "text"], ["click", "a"]],
    [["click", "a"], ["contains", "body", ""]]
])
def test_declarative_actions_only(steps):
    with pytest.raises(ValueError):
        parse_plan(json.dumps(steps))


def test_full_browser_repair(monkeypatch, tmp_path):
    """Real HTTP, Electron, pytest, repair and ZIP. No paid model calls."""
    binary = Path(os.getenv("QF_ELECTRON_BIN") or
                  server.ROOT / "desktop-electron/node_modules/electron/dist/electron.exe")
    if not binary.is_file():
        pytest.skip("Electron is not installed")
    monkeypatch.setenv("QF_ELECTRON_BIN", str(binary.resolve()))
    monkeypatch.delenv("QF_DISABLE_LLM", raising=False)
    monkeypatch.setattr(server, "runtime", server.default_runtime())
    monkeypatch.setattr(server, "broadcast", AsyncMock())
    monkeypatch.setattr(server, "store", server.SnapshotStore(tmp_path / "team.db"))
    monkeypatch.setattr(server, "DELIVERY_ROOT", server.ROOT / "generated_repos" / "_module_tests")
    calls = []
    def invoke(role, prompt):
        if prompt.startswith("QF_OPTIONS "):
            return options()
        if "进行接口互审" in prompt:
            return "PASS\nAPI matches"
        calls.append(role)
        if role == "frontend" and calls.count(role) == 2:
            assert "slow5" in prompt
        else:
            assert "simple5" in prompt
        if role == "master":
            return "# Counter\nGET /api/count returns 42"
        if role == "reviewer":
            assert "tests/browser.json" in prompt and "app/modules/data.py" in prompt
            return "PASS\nChecked API and button."
        if role == "backend":
            return """@@file app/main.py
from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from app.modules.data import count
app = FastAPI()
root = Path(__file__).parent / 'static'
app.mount('/static', StaticFiles(directory=root))
@app.get('/')
def home(): return FileResponse(root / 'index.html')
@app.get('/api/health')
def health(): return {'ok':True}
@app.get('/api/count')
def get_count(): return {'n':count}
@@file app/modules/data.py
count = 42"""
        if role == "frontend":
            first = calls.count(role) == 1
            if not first:
                assert "browser.flow" in prompt
            return """@@file app/static/app.js
document.body.innerHTML = '<button>Run</button><div id="out">Ready</div>';
document.querySelector('button').onclick = async () => {
 const api = await import('/static/modules/api.js');
 document.querySelector('#out').textContent = await api.read();
};
@@file app/static/modules/api.js
export async function read(){return """ + ("0" if first else "(await (await fetch('/api/count')).json()).n") + ";}"
        return """@@file tests/test_smoke.py
from fastapi.testclient import TestClient
from app.main import app
def test_count():
    response = TestClient(app).get('/api/count')
    assert response.status_code == 200
    assert response.json()['n'] == 42
@@file tests/browser.json
[["click","button"],["contains","#out","42"]]"""

    monkeypatch.setattr(LLM, "invoke_agent", invoke)
    task = server.runtime.add_task("counter web", "master", 0, 0, source="desktop")
    asyncio.run(server.execute_task(server.runtime.dispatch_next()))
    events = task.timeline
    for e in events:
        if e["type"] in ("browser_check", "blocked", "decision_observed"):
            print(e["agent_id"], e["message"])
    assert task.status == server.TaskStatus.DONE
    for kind in ("decision_selected", "decision_observed"):
        assert {e["agent_id"] for e in events if e["type"] == kind} == set(server.runtime.agents)
    assert calls.count("frontend") == 2 and calls.count("tester") == 1
    assert sum(e["type"] == "browser_check" for e in events) == 2
    delivery = server.store.recent_project_deliveries()[0]
    with ZipFile(delivery["package_path"]) as archive:
        for path in ("app/static/modules/api.js", "app/modules/data.py", "tests/browser.json"):
            assert any(name.endswith("/" + path) for name in archive.namelist())
