"""Exercise actual team orchestration without model or network access."""

import asyncio
import sys
from pathlib import Path
from threading import Barrier
from unittest.mock import AsyncMock, Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import LLM
import orchestrator
import server


@pytest.fixture
def team(monkeypatch, tmp_path):
    monkeypatch.delenv("QF_DISABLE_LLM", raising=False)
    monkeypatch.setattr(orchestrator, "_idempotency_cache", {})
    monkeypatch.setattr(server, "store", server.SnapshotStore(tmp_path / "team.db"))
    monkeypatch.setattr(server, "runtime", server.default_runtime())
    monkeypatch.setattr(server, "broadcast", AsyncMock())
    package = Mock(return_value={"status": "ready", "last_test_status": "passed", "package_name": "team.zip"})
    monkeypatch.setattr(server, "build_project_delivery", package)
    prompts = {role: [] for role in server.runtime.agents}
    parallel = Barrier(2, timeout=5)


    def run(*reviews, policy=None):
        verdicts = iter(reviews)

        def respond(role, prompt):
            if prompt.startswith("QF_OPTIONS "):
                import json
                return json.dumps([{"name": branch, "variants": [
                    {"action": role + branch + str(i), "check": "verify", "coverage": i,
                     "testability": 4, "risk": 1} for i in (2, 4)
                ]} for branch in ("A", "B")])
            assert "进行接口互审" not in prompt
            prompts[role].append(prompt)
            if role in ("frontend", "backend") and len(prompts[role]) == 1:
                parallel.wait()
            if role == "reviewer":
                return next(verdicts, "PASS\nChecked.")
            return {
                "master": "shared_contract",
                "frontend": f"const ui_marker = {len(prompts[role])};",
                "backend": f"api_marker = {len(prompts[role])}",
                "tester": '@@file tests/browser.json\n[["click","button"],["contains","body","Saved"]]\n@@file tests/test_smoke.py\n' + "def test_marker():\n    r = client.post('/items')\n    assert r.status_code == 200\n    assert r.json()",
            }[role]

        monkeypatch.setattr(LLM, "invoke_agent", respond)
        task = server.runtime.add_task("demo", "master", 0, 0, source="desktop")
        task.review_policy = policy
        asyncio.run(server.execute_task(server.runtime.dispatch_next()))
        return task

    return run, prompts, package


def test_review_routes_one_revision_then_retests(team):
    run, prompts, package = team
    task = run("REVISE backend\nmissing validation", "PASS\nFixed.")
    assert task.status == server.TaskStatus.DONE
    assert len(prompts["frontend"]) == 1
    assert all("shared_contract" in prompts[role][0] for role in ("frontend", "backend"))
    assert "missing validation" in prompts["backend"][1]
    for n in range(2):
        assert "ui_marker" in prompts["tester"][n]
        assert f"api_marker = {n + 1}" in prompts["tester"][n]
        assert "test_marker" in prompts["reviewer"][n]
        assert f"api_marker = {n + 1}" in prompts["reviewer"][n]
    package.assert_called_once()
    assert server.runtime.completed_total == 1


@pytest.mark.parametrize("reviews", [
    ["REVISE tester\ncoverage", "REVISE tester\nstill missing"],
    ["unstructured response", "still invalid"],
])
def test_review_failure_blocks_packaging(team, reviews):
    run, prompts, package = team
    task = run(*reviews)
    assert task.status == server.TaskStatus.BLOCKED
    assert len(prompts["reviewer"]) == len(reviews)
    package.assert_not_called()


def test_invalid_review_format_gets_one_correction(team):
    run, prompts, package = team
    assert run("PASS frontend/backend/tester", "PASS\nchecked").status == server.TaskStatus.DONE
    assert len(prompts["reviewer"]) == 2
    package.assert_called_once()


def test_failed_delivery_stays_in_queue(team):
    run, _, package = team
    package.return_value["last_test_status"] = "failed"
    task = run()
    assert task.status == server.TaskStatus.BLOCKED
    assert server.runtime.completed_total == 0
    assert not any(e.type == "collab_done" for e in server.runtime.events)


def test_offline_is_not_reported_as_reviewed(team, monkeypatch):
    run, prompts, _ = team
    monkeypatch.setenv("QF_DISABLE_LLM", "1")
    task = run()
    assert task.status == server.TaskStatus.BLOCKED
    assert not any(prompts.values())
    team[2].assert_not_called()


def test_reviewer_is_sole_decision_maker(team):
    run, prompts, _ = team
    task = run()
    assert task.status == server.TaskStatus.DONE
    assert not any(e["type"].startswith("peer_") for e in task.timeline)
    assert len(prompts["reviewer"]) == 1
    assert "ui_marker" in prompts["reviewer"][0] and "api_marker" in prompts["reviewer"][0]


def test_profile_checks_each_rule_during_review_and_revision(team):
    from qflow_app.review_policy import Policy
    policy = Policy.parse({"name": "A 客户", "rules": ["订单必须幂等", "金额禁止浮点"]})
    run, prompts, package = team
    task = run("REVISE backend\nR1 FAIL: 缺少请求编号\nR2 OK: 整数分",
               "PASS\nR1 OK: 按请求编号去重\nR2 OK: 整数分", policy=policy)
    assert task.status == server.TaskStatus.DONE
    for role in server.runtime.agents:
        assert all("金额禁止浮点" in prompt for prompt in prompts[role])
    assert "缺少请求编号" in prompts["backend"][1]
    assert len(prompts["reviewer"]) == 2
    package.assert_called_once()


def test_incomplete_profile_review_blocks_delivery(team):
    from qflow_app.review_policy import Policy
    run, _, package = team
    task = run("PASS\nR1 FAIL: 违规", "PASS\n未核对", policy=Policy.parse({"name":"B", "rules":["统一响应"]}))
    assert task.status == server.TaskStatus.BLOCKED
    package.assert_not_called()


def test_team_records_exact_input_versions(team):
    run, _, _ = team
    task = run("REVISE backend\nmissing validation", "PASS\nFixed.")
    events = server.runtime.snapshot()["traces"][task.id]
    versions = [e["output"]["id"] for e in events if e["type"] == "code_generated" and e["agent_id"] == "backend"]
    assert len(set(versions)) == 2
    handoff = next(e["inputs"] for e in events if e["type"] == "implementation_ready")
    assert handoff[-1]["id"] == versions[0]
    used = [ref["id"] for e in events if e["type"] == "qa_started" for ref in e["inputs"] if ref["role"] == "backend"]
    assert used == versions
    assert all("code_text" not in str(e) for e in events)


def test_runtime_repair_keeps_original_tests(team):
    run, prompts, package = team
    package.side_effect = [
        {"status": "failed", "repair_evidence": "expected 201 got 500"},
        {"status": "ready", "last_test_status": "passed", "package_name": "fixed.zip"},
    ]
    assert run().status == server.TaskStatus.DONE
    assert "expected 201 got 500" in prompts["backend"][1]
    assert len(prompts["tester"]) == 1
    assert len(prompts["reviewer"]) == package.call_count == 2


def test_repeated_runtime_failure_stops(team):
    run, _, package = team
    package.return_value = {"status": "failed", "repair_evidence": "test failed"}
    assert run().status == server.TaskStatus.BLOCKED
    assert package.call_count == 2


def test_empty_tests_rejected():
    for code in ("def test_it(): pass", "def test_it(): assert True"):
        assert not server.check_team_file("project/tests/test_smoke.py", code)["ok"]


def test_quality_retry_replaces_invalid_file(team, monkeypatch):
    task = server.runtime.add_task("notes", "master", 0, 0, source="desktop")
    respond = Mock(side_effect=["def broken(", "from fastapi import FastAPI\napp = FastAPI()"])
    monkeypatch.setattr(LLM, "invoke_agent", respond)
    item = server.record_generated_code_for_task(task.id, "backend", phase="parallel_dev")
    assert item["status"] == "validated" and item["source"] == "llm"
    assert respond.call_count == 2
    assert "def broken(" in respond.call_args.args[1]


def test_homepage_404_fails_verification(tmp_path):
    from quantumflow_core.verifier import ProjectVerifier
    from quantumflow_core.workspace import Workspace

    app = tmp_path / "app"
    app.mkdir()
    (app / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()", "utf8")
    report = ProjectVerifier(Workspace(tmp_path)).verify(tmp_path)
    assert not report.ok
    assert any(s.name == "python.fastapi-smoke" and s.status == "failed" for s in report.steps)

def test_second_owner_gets_actionable_handoff(team):
    run, prompts, package = team
    task = run("REVISE backend\nmissing limit", "REVISE frontend\nshow limit", "PASS\nBoth addressed")
    assert task.status == server.TaskStatus.DONE
    assert len(prompts["frontend"]) == len(prompts["backend"]) == 2
    assert "api_marker = 2" in prompts["frontend"][1]
    assert "show limit" in prompts["frontend"][1]
    assert len(prompts["tester"]) == len(prompts["reviewer"]) == 3
    assert "ui_marker = 2" in prompts["tester"][2]
    assert "ui_marker = 2" in prompts["reviewer"][2]
    package.assert_called_once()


def test_revision_budget_blocks_third_owner(team):
    run, prompts, package = team
    task = run("REVISE tester\ncover limit", "REVISE backend\nmissing limit", "REVISE frontend\nshow limit")
    assert task.status == server.TaskStatus.BLOCKED
    assert len(prompts["reviewer"]) == 3
    assert len(prompts["frontend"]) == 1
    assert "cover limit" in prompts["tester"][1]
    assert "test_marker" in prompts["tester"][2]
    package.assert_not_called()
