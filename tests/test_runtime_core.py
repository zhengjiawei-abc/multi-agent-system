from __future__ import annotations

import importlib.util
import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from quantumflow_core import (
    CommandRunner,
    ExecutionPolicy,
    ProjectVerifier,
    ToolCallingAgent,
    VisionEngine,
    Workspace,
    build_default_registry,
)
from quantumflow_core.project_pipeline import Artifact, ProjectPipeline
from quantumflow_core.verifier import VerificationResult


def make_runtime(tmp_path: Path, allow_shell: bool = False):
    workspace = Workspace(tmp_path)
    policy = ExecutionPolicy(
        workspace_root=tmp_path,
        allow_shell=allow_shell,
        allow_dependency_install=False,
    )
    runner = CommandRunner(workspace, policy)
    return workspace, runner, policy


def test_workspace_blocks_path_escape(tmp_path):
    workspace = Workspace(tmp_path)
    with pytest.raises(ValueError):
        workspace.resolve("../outside.txt")
    target = workspace.write_text("safe/file.txt", "hello")
    assert target.read_text(encoding="utf-8") == "hello"


def test_command_runner_executes_with_confined_cwd(tmp_path):
    workspace, runner, _ = make_runtime(tmp_path)
    workspace.write_text("project/marker.txt", "ok")
    result = runner.run(
        [sys.executable, "-c", "from pathlib import Path; print(Path('marker.txt').read_text())"],
        cwd="project",
        timeout=10,
    )
    assert result.ok
    assert "ok" in result.output


def test_command_runner_timeout_kills_process(tmp_path):
    _, runner, _ = make_runtime(tmp_path)
    result = runner.run(
        [sys.executable, "-c", "import time; time.sleep(3)"],
        timeout=1,
    )
    assert not result.ok
    assert result.timed_out


def test_shell_mode_is_disabled_by_default(tmp_path):
    _, runner, _ = make_runtime(tmp_path)
    with pytest.raises(PermissionError):
        runner.run("echo should-not-run", shell=True, shell_name="powershell")


def test_tool_registry_executes_write_read_and_command(tmp_path):
    workspace, _, policy = make_runtime(tmp_path)
    registry = build_default_registry(workspace, policy, python_executable=sys.executable)
    write = registry.execute(
        "workspace.write",
        {"path": "runtime/tool.txt", "content": "tool-ok"},
    )
    assert write.ok
    read = registry.execute("workspace.read", {"path": "runtime/tool.txt"})
    assert read.ok
    assert read.data["content"] == "tool-ok"
    command = registry.execute(
        "command.run",
        {
            "command": [sys.executable, "-c", "print('cli-ok')"],
            "cwd": "runtime",
        },
    )
    assert command.ok
    assert "cli-ok" in command.data["output"]


def test_project_verifier_runs_real_pytest(tmp_path):
    workspace, runner, policy = make_runtime(tmp_path)
    project = workspace.materialize(
        "projects/python-demo",
        {
            "requirements.txt": "",
            "app.py": "def add(a, b):\n    return a + b\n",
            "tests/test_app.py": (
                "from app import add\n\n"
                "def test_add():\n"
                "    assert add(2, 3) == 5\n"
            ),
        },
    )
    verifier = ProjectVerifier(workspace, runner, python_executable=sys.executable)
    result = verifier.verify(project)
    assert result.ok, result.to_dict()
    assert any(step.name == "python.pytest" and step.status == "passed" for step in result.steps)


def test_agent_tool_loop_keeps_observations(tmp_path):
    workspace, _, policy = make_runtime(tmp_path)
    registry = build_default_registry(workspace, policy, python_executable=sys.executable)
    agent = ToolCallingAgent("backend", registry, max_steps=4)
    result = agent.run_actions(
        "create a marker and execute it",
        [
            {"tool": "workspace.write", "arguments": {"path": "agent/marker.py", "content": "print('agent-ok')\n"}},
            {
                "tool": "command.run",
                "arguments": {
                    "command": [sys.executable, "agent/marker.py"],
                    "cwd": ".",
                },
            },
        ],
    )
    assert result.ok
    assert [step.tool for step in result.steps] == ["workspace.write", "command.run"]
    assert "agent-ok" in result.steps[-1].result["data"]["output"]


class SequenceVerifier:
    def __init__(self, states: list[bool]):
        self.states = list(states)

    def verify(self, project_path, **_kwargs):
        ok = self.states.pop(0) if self.states else False
        return VerificationResult(
            ok=ok,
            project_path=str(project_path),
            project_kind="python",
            summary="passed" if ok else "failed",
        )


def test_project_pipeline_repairs_failed_agent_artifact(tmp_path):
    workspace = Workspace(tmp_path)
    pipeline = ProjectPipeline(
        workspace,
        verifier=SequenceVerifier([False, True]),
    )
    result = pipeline.build_and_verify(
        "project",
        {"main.py": "print('base')\n"},
        artifacts=[Artifact("project/main.py", "print('broken')\n", "backend")],
        repair=lambda _project, _verification, _attempt: {"main.py": "print('fixed')\n"},
        max_repair_attempts=1,
    )
    assert result.ok
    assert result.used_artifacts == ["project/main.py"]
    assert result.repair_attempts == 1
    assert (tmp_path / "project" / "main.py").read_text(encoding="utf-8") == "print('fixed')\n"


def test_project_pipeline_reports_rejected_artifacts_after_fallback(tmp_path):
    workspace = Workspace(tmp_path)
    pipeline = ProjectPipeline(
        workspace,
        verifier=SequenceVerifier([False, True]),
    )
    result = pipeline.build_and_verify(
        "project",
        {"main.py": "print('base')\n"},
        artifacts=[Artifact("project/main.py", "print('broken')\n", "backend")],
        max_repair_attempts=0,
    )
    assert result.ok
    assert result.used_artifacts == []
    assert result.rejected_artifacts == ["project/main.py"]


@pytest.mark.skipif(importlib.util.find_spec("cv2") is None, reason="opencv is not installed")
def test_vision_inspect_with_opencv(tmp_path):
    import cv2
    import numpy as np

    workspace = Workspace(tmp_path)
    image_path = workspace.resolve("vision/pixel.png")
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image = np.zeros((2, 3, 3), dtype=np.uint8)
    image[:, :, 1] = 128
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    image_path.write_bytes(encoded.tobytes())
    result = VisionEngine(tmp_path).inspect_image(image_path)
    assert result["ok"] is True
    assert result["width"] == 3
    assert result["height"] == 2


@pytest.mark.skipif(
    importlib.util.find_spec("rapidocr_onnxruntime") is None,
    reason="rapidocr is not installed",
)
def test_vision_ocr_with_rapidocr(tmp_path):
    import cv2
    import numpy as np

    image = np.full((180, 760, 3), 255, dtype=np.uint8)
    cv2.putText(
        image,
        "HELLO QUANTUMFLOW 123",
        (24, 110),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.8,
        (0, 0, 0),
        4,
        cv2.LINE_AA,
    )
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    image_path = tmp_path / "ocr.png"
    image_path.write_bytes(encoded.tobytes())
    result = VisionEngine(tmp_path).ocr_image(image_path, min_confidence=0.1)
    assert result["backend"] == "rapidocr-onnxruntime"
    assert "QUANTUM" in result["text"].upper()
    assert "123" in result["text"]


@pytest.mark.skipif(
    importlib.util.find_spec("ultralytics") is None,
    reason="ultralytics is not installed",
)
def test_vision_yolo_loads_local_model(tmp_path):
    model_path = Path(__file__).resolve().parent.parent / "models" / "yolo11n.pt"
    if not model_path.exists():
        pytest.skip("local yolo11n.pt model is not present")
    image_path = Path(__file__).resolve().parent.parent / "assets" / "quantumflow-icon.png"
    result = VisionEngine(tmp_path).detect_image(
        image_path,
        model_path=model_path,
        confidence=0.25,
        save_annotated=False,
    )
    assert result["backend"] == "ultralytics"
    assert result["count"] >= 0
