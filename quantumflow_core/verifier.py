from __future__ import annotations

import json
import os
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .command_runner import CommandRunner
from .models import CommandResult, ExecutionPolicy
from .workspace import Workspace


@dataclass
class VerificationStep:
    name: str
    status: str
    command: list[str] = field(default_factory=list)
    duration_ms: int = 0
    output: str = ""
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.status in {"passed", "skipped"}

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "command": self.command,
            "duration_ms": self.duration_ms,
            "output": self.output,
            "reason": self.reason,
        }


@dataclass
class VerificationResult:
    ok: bool
    project_path: str
    project_kind: str
    steps: list[VerificationStep] = field(default_factory=list)
    duration_ms: int = 0
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "project_path": self.project_path,
            "project_kind": self.project_kind,
            "duration_ms": self.duration_ms,
            "summary": self.summary,
            "steps": [step.to_dict() for step in self.steps],
        }


class ProjectVerifier:
    """Runs a project instead of treating source text as proof of quality."""

    def __init__(
        self,
        workspace: Workspace,
        runner: CommandRunner | None = None,
        python_executable: str | None = None,
    ):
        self.workspace = workspace
        self.runner = runner or CommandRunner(workspace)
        self.python_executable = python_executable or sys.executable

    def verify(
        self,
        project_path: str | Path,
        allow_install: bool | None = None,
        timeout: int | None = None,
    ) -> VerificationResult:
        started = time.monotonic()
        project = self.workspace.resolve(project_path)
        if not project.is_dir():
            return VerificationResult(
                ok=False,
                project_path=str(project),
                project_kind="missing",
                summary="Project directory does not exist.",
            )

        package_json = project / "package.json"
        python_manifest = next(
            (
                item
                for item in ("pyproject.toml", "requirements.txt", "setup.py", "app/main.py")
                if (project / item).exists()
            ),
            None,
        )
        kinds = []
        if package_json.exists():
            kinds.append("node")
        if python_manifest:
            kinds.append("python")
        if not kinds and (project / "index.html").exists():
            kinds.append("static")
        project_kind = "+".join(kinds) or "generic"

        steps: list[VerificationStep] = []
        steps.append(self._structure_step(project, project_kind))
        if self._manifest_verify_commands(project):
            steps.extend(self._run_manifest_commands(project, timeout))
        else:
            if "node" in kinds:
                steps.extend(self._verify_node(project, allow_install, timeout))
            if "python" in kinds:
                steps.extend(self._verify_python(project, timeout))
            if project_kind == "static":
                steps.extend(self._verify_static(project, timeout))

        failed = [step for step in steps if step.status in {"failed", "blocked"}]
        ok = not failed
        summary = (
            f"{project_kind} project passed {sum(1 for step in steps if step.status == 'passed')} runtime checks."
            if ok
            else "Runtime verification failed: "
            + "; ".join(f"{step.name}: {step.reason or 'failed'}" for step in failed[:4])
        )
        return VerificationResult(
            ok=ok,
            project_path=str(project),
            project_kind=project_kind,
            steps=steps,
            duration_ms=int((time.monotonic() - started) * 1000),
            summary=summary,
        )

    def _structure_step(self, project: Path, kind: str) -> VerificationStep:
        if kind == "missing":
            return VerificationStep("structure", "failed", reason="Missing project directory.")
        if not any(project.iterdir()):
            return VerificationStep("structure", "failed", reason="Project directory is empty.")
        return VerificationStep("structure", "passed", reason=f"Detected {kind} project layout.")

    def _verify_python(self, project: Path, timeout: int | None) -> list[VerificationStep]:
        steps = [
            self._run_step(
                "python.compile",
                [self.python_executable, "-m", "compileall", "-q", "."],
                project,
                timeout,
            )
        ]
        test_files = list((project / "tests").glob("test_*.py")) if (project / "tests").is_dir() else []
        if test_files:
            steps.append(
                self._run_step(
                    "python.pytest",
                    [self.python_executable, "-m", "pytest", "-q"],
                    project,
                    timeout,
                    env={"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
                )
            )
        if (project / "app" / "main.py").exists():
            smoke = (
                "from fastapi.testclient import TestClient\n"
                "from app.main import app\n"
                "with TestClient(app) as client:\n"
                "    response = client.get('/')\n"
                "    assert response.status_code == 200, response.status_code\n"
                "    print('FastAPI application imported and served a real request')\n"
            )
            if (project / "app/static/app.js").is_file():
                smoke += (
                    "    assert 'text/html' in response.headers.get('content-type', '')\n"
                    "    assert '/static/app.js' in response.text\n"
                    "    js = client.get('/static/app.js')\n"
                    "    assert js.status_code == 200 and js.content == open('app/static/app.js','rb').read()\n"
                    "    assert client.get('/api/health').status_code == 200\n"
                )
            steps.append(
                self._run_step(
                    "python.fastapi-smoke",
                    [self.python_executable, "-c", smoke],
                    project,
                    timeout,
                )
            )
        return steps

    def _verify_node(
        self,
        project: Path,
        allow_install: bool | None,
        timeout: int | None,
    ) -> list[VerificationStep]:
        steps: list[VerificationStep] = []
        package = self._read_package_json(project)
        scripts = package.get("scripts") if isinstance(package.get("scripts"), dict) else {}
        package_manager, pm_command = self._package_manager(project)
        pm_executable = self.runner.which(pm_command)
        if not pm_executable:
            return [VerificationStep("node.install", "blocked", reason=f"{pm_command} is not installed.")]

        install_allowed = (
            self.runner.policy.allow_dependency_install if allow_install is None else bool(allow_install)
        )
        if not (project / "node_modules").exists():
            if install_allowed:
                steps.append(
                    self._run_step(
                        f"node.install[{package_manager}]",
                        [pm_executable, "install", "--no-audit", "--no-fund"]
                        if package_manager == "npm"
                        else [pm_executable, "install"],
                        project,
                        max(120, timeout or 0) if timeout else 180,
                    )
                )
            else:
                steps.append(
                    VerificationStep(
                        "node.install",
                        "skipped",
                        reason="node_modules is missing and dependency installation is disabled.",
                    )
                )

        if scripts.get("build"):
            if (project / "node_modules").exists():
                steps.append(
                    self._run_step("node.build", [pm_executable, "run", "build"], project, timeout)
                )
            else:
                steps.append(
                    VerificationStep(
                        "node.build",
                        "blocked",
                        reason="Build needs node_modules; enable dependency installation to run it.",
                    )
                )
        if scripts.get("test"):
            steps.append(
                self._run_step(
                    "node.test",
                    [pm_executable, "run", "test"],
                    project,
                    timeout,
                    env={"CI": "1"},
                )
            )
        if not scripts.get("build") and not scripts.get("test"):
            entry = next(
                (
                    path
                    for path in (
                        project / "src" / "main.js",
                        project / "app.js",
                        project / "index.js",
                    )
                    if path.exists()
                ),
                None,
            )
            if entry:
                steps.append(
                    self._run_step(
                        "node.syntax",
                        [self.runner.which("node") or "node", "--check", str(entry.relative_to(project))],
                        project,
                        timeout,
                    )
                )
        return steps

    def _verify_static(self, project: Path, timeout: int | None) -> list[VerificationStep]:
        node = self.runner.which("node")
        if not node:
            return [VerificationStep("static.syntax", "blocked", reason="node is not installed.")]
        js_files = [path for path in project.rglob("*.js") if "node_modules" not in path.parts][:8]
        steps = []
        for path in js_files:
            steps.append(
                self._run_step(
                    f"static.syntax[{path.name}]",
                    [node, "--check", str(path.relative_to(project))],
                    project,
                    timeout,
                )
            )
        return steps or [VerificationStep("static.syntax", "skipped", reason="No JavaScript files detected.")]

    def _manifest_verify_commands(self, project: Path) -> list[dict[str, Any]]:
        for name in ("quantumflow.project.json", "qf.project.json"):
            path = project / name
            if not path.exists():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return []
            commands = data.get("verify") if isinstance(data, dict) else None
            return commands if isinstance(commands, list) else []
        return []

    def _run_manifest_commands(self, project: Path, timeout: int | None) -> list[VerificationStep]:
        steps: list[VerificationStep] = []
        for index, item in enumerate(self._manifest_verify_commands(project), start=1):
            if not isinstance(item, dict) or not item.get("command"):
                continue
            steps.append(
                self._run_step(
                    str(item.get("name") or f"manifest[{index}]"),
                    item["command"],
                    project / str(item.get("cwd") or "."),
                    int(item.get("timeout") or timeout or self.runner.policy.timeout_seconds),
                    shell=bool(item.get("shell", False)),
                )
            )
        return steps or [VerificationStep("manifest", "skipped", reason="No verify commands declared.")]

    def _run_step(
        self,
        name: str,
        command: Any,
        cwd: Path,
        timeout: int | None,
        env: dict[str, Any] | None = None,
        shell: bool = False,
    ) -> VerificationStep:
        try:
            result = self.runner.run(command, cwd=cwd, timeout=timeout, env=env, shell=shell)
        except Exception as exc:  # policy errors are verification failures
            return VerificationStep(name, "failed", command=self._command_list(command), reason=str(exc))
        return VerificationStep(
            name=name,
            status="passed" if result.ok else "failed",
            command=result.command,
            duration_ms=result.duration_ms,
            output=result.output,
            reason="" if result.ok else (result.error or f"exit code {result.returncode}"),
        )

    def _read_package_json(self, project: Path) -> dict[str, Any]:
        try:
            data = json.loads((project / "package.json").read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _package_manager(self, project: Path) -> tuple[str, str]:
        if (project / "pnpm-lock.yaml").exists() and self.runner.which("pnpm"):
            return "pnpm", "pnpm"
        if (project / "yarn.lock").exists() and self.runner.which("yarn"):
            return "yarn", "yarn"
        return "npm", "npm"

    @staticmethod
    def _command_list(command: Any) -> list[str]:
        if isinstance(command, str):
            return [command]
        try:
            return [str(item) for item in command]
        except TypeError:
            return []
