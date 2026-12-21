from __future__ import annotations

import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from .verifier import ProjectVerifier, VerificationResult
from .workspace import Workspace


@dataclass
class Artifact:
    target_key: str
    code_text: str
    agent_id: str = ""


@dataclass
class PipelineResult:
    ok: bool
    project_path: str
    used_artifacts: list[str] = field(default_factory=list)
    rejected_artifacts: list[str] = field(default_factory=list)
    verification: VerificationResult | None = None
    repair_attempts: int = 0
    duration_ms: int = 0
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "project_path": self.project_path,
            "used_artifacts": self.used_artifacts,
            "rejected_artifacts": self.rejected_artifacts,
            "verification": self.verification.to_dict() if self.verification else None,
            "repair_attempts": self.repair_attempts,
            "duration_ms": self.duration_ms,
            "summary": self.summary,
        }


class ProjectPipeline:
    """Materialize, execute, verify, and repair a generated project."""

    def __init__(self, workspace: Workspace, verifier: ProjectVerifier | None = None):
        self.workspace = workspace
        self.verifier = verifier or ProjectVerifier(workspace)

    def build_and_verify(
        self,
        project_relative: str,
        base_files: dict[str, str],
        artifacts: Iterable[Artifact] | None = None,
        verify_timeout: int | None = None,
        allow_install: bool | None = None,
        repair: Callable[[Path, VerificationResult, int], dict[str, str] | None] | None = None,
        max_repair_attempts: int = 2,
        retain_failed: bool = False,
    ) -> PipelineResult:
        started = time.monotonic()
        project = self.workspace.materialize(project_relative, base_files)
        artifacts = [item for item in (artifacts or []) if item.code_text.strip()]
        base_targets = {str(path).replace("\\", "/").lstrip("/") for path in base_files}
        used: list[str] = []
        rejected: list[str] = [
            item.target_key
            for item in artifacts
            if self._artifact_relative(item.target_key) not in base_targets
        ]
        artifacts = [
            item
            for item in artifacts
            if self._artifact_relative(item.target_key) in base_targets
        ]

        overlay_errors = self._overlay_artifacts(project, artifacts)
        if overlay_errors:
            rejected.extend(overlay_errors)
        used = [
            item.target_key
            for item in artifacts
            if item.target_key not in overlay_errors
        ]
        verification = self.verifier.verify(
            project,
            allow_install=allow_install,
            timeout=verify_timeout,
        )

        repair_attempts = 0
        artifact_candidates = list(used)
        if not verification.ok and artifact_candidates and repair:
            while repair_attempts < max_repair_attempts:
                repair_attempts += 1
                patch_files = repair(project, verification, repair_attempts)
                if not patch_files:
                    break
                self._write_patch_files(project, patch_files)
                verification = self.verifier.verify(
                    project,
                    allow_install=allow_install,
                    timeout=verify_timeout,
                )
                if verification.ok:
                    break

        if not verification.ok and artifact_candidates and not retain_failed:
            rejected.extend(artifact_candidates)
            used = []
            self.workspace.materialize(project_relative, base_files)
            verification = self.verifier.verify(
                project,
                allow_install=allow_install,
                timeout=verify_timeout,
            )

        while not verification.ok and repair and repair_attempts < max_repair_attempts:
            repair_attempts += 1
            patch_files = repair(project, verification, repair_attempts)
            if not patch_files:
                break
            self._write_patch_files(project, patch_files)
            verification = self.verifier.verify(
                project,
                allow_install=allow_install,
                timeout=verify_timeout,
            )

        summary = verification.summary
        if rejected and not used:
            summary += " Agent artifacts were rejected after they failed real execution or repair."
        elif repair_attempts and used and verification.ok:
            summary += f" Agent artifacts passed after {repair_attempts} repair attempt(s)."
        return PipelineResult(
            ok=verification.ok,
            project_path=str(project),
            used_artifacts=used,
            rejected_artifacts=rejected,
            verification=verification,
            repair_attempts=repair_attempts,
            duration_ms=int((time.monotonic() - started) * 1000),
            summary=summary,
        )

    def rebuild(
        self,
        project_relative: str,
        base_files: dict[str, str],
        verify_timeout: int | None = None,
        allow_install: bool | None = None,
    ) -> PipelineResult:
        return self.build_and_verify(
            project_relative,
            base_files,
            artifacts=[],
            verify_timeout=verify_timeout,
            allow_install=allow_install,
        )

    def _overlay_artifacts(self, project: Path, artifacts: list[Artifact]) -> list[str]:
        errors: list[str] = []
        for artifact in artifacts:
            relative = self._artifact_relative(artifact.target_key)
            target = (project / relative).resolve(strict=False)
            try:
                target.relative_to(project.resolve())
            except ValueError:
                errors.append(artifact.target_key)
                continue
            if not relative or relative.endswith("/"):
                errors.append(artifact.target_key)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(artifact.code_text, encoding="utf-8")
        return errors

    @staticmethod
    def _artifact_relative(target_key: str) -> str:
        relative = str(target_key or "").replace("\\", "/").lstrip("/")
        if relative.startswith("project/"):
            relative = relative[len("project/") :]
        return relative

    def _write_patch_files(self, project: Path, files: dict[str, str]) -> None:
        root = project.resolve()
        for relative, content in files.items():
            target = (project / str(relative).replace("\\", "/")).resolve(strict=False)
            try:
                target.relative_to(root)
            except ValueError as exc:
                raise ValueError(f"Repair path escapes project: {relative}") from exc
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
