from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Dict, List

from fastapi import Body, FastAPI, HTTPException

from qflow_app.projects.spec import (
    safe_repo_name,
)
from qflow_app.projects.validation import (
    is_legacy_stub_artifact,
)


def register(
    app: FastAPI,
    *,
    GENERATED_REPOS_ROOT,
    INTERNAL_REPO_EXCLUDED_DIRS,
    INTERNAL_REPO_TEXT_EXTENSIONS,
    INTERNAL_REPO_TEXT_NAMES,
    ROOT,
    broadcast,
    get_runtime,
    register_imported_project_delivery,
    runtime_snapshot,
    store,
) -> None:
    @app.get("/api/team-runs")
    async def team_runs() -> list[dict]:
        return store.recent_runs()

    @app.get("/api/code-artifacts/{artifact_id:int}")
    async def read_artifact(artifact_id: int) -> dict:
        artifact = store.artifact_by_id(artifact_id)
        if not artifact or is_legacy_stub_artifact(artifact):
            raise HTTPException(status_code=404, detail="Artifact not found")
        return artifact

    @app.get("/api/code-artifacts")
    async def code_artifacts(limit: int = 50) -> List[Dict[str, Any]]:
        artifacts = store.recent_code_artifacts(limit=max(1, min(limit * 3, 200)))
        visible = [artifact for artifact in artifacts if not is_legacy_stub_artifact(artifact)]
        return visible[: max(1, min(limit, 200))]

    @app.get("/api/internal-repos")
    async def internal_repos(limit: int = 80) -> List[Dict[str, Any]]:
        rows = scan_internal_repositories(limit=max(1, min(limit, 120)))
        return rows

    def scan_internal_repositories(limit: int = 80) -> List[Dict[str, Any]]:
        roots: List[Path] = []
        if ROOT.exists():
            roots.append(ROOT)
            for child in sorted(ROOT.iterdir(), key=lambda item: item.name.lower()):
                if child.is_dir() and child.name not in INTERNAL_REPO_EXCLUDED_DIRS:
                    roots.append(child)
        repos: List[Dict[str, Any]] = []
        seen: set[str] = set()
        for path in roots:
            if len(repos) >= limit:
                break
            resolved = path.resolve()
            if str(resolved) in seen:
                continue
            seen.add(str(resolved))
            repo = build_internal_repo_row(resolved)
            if repo:
                repos.append(repo)
        return repos

    def build_internal_repo_row(path: Path) -> Dict[str, Any] | None:
        if not path.exists() or not path.is_dir():
            return None
        files = collect_repo_files(path)
        if not files:
            return None
        name = path.name if path != ROOT else "agent-workspace"
        return {
            "id": safe_repo_name(name).lower() or "agent-workspace",
            "name": name,
            "desc": str(path),
            "lang": infer_repo_language(files),
            "stars": 0,
            "workspace": True,
            "path": str(path),
            "files": files,
        }

    def collect_repo_files(path: Path, max_files: int = 140, max_depth: int = 5) -> Dict[str, List[str]]:
        files: Dict[str, List[str]] = {}
        stack: List[tuple[Path, int]] = [(path, 0)]
        root = path.resolve()
        while stack and len(files) < max_files:
            current, depth = stack.pop()
            if depth > max_depth:
                continue
            try:
                children = sorted(current.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
            except OSError:
                continue
            for child in children:
                if len(files) >= max_files:
                    break
                if child.name in INTERNAL_REPO_EXCLUDED_DIRS or child.name.startswith(".pytest_cache"):
                    continue
                if child.is_dir():
                    stack.append((child, depth + 1))
                    continue
                if not is_internal_repo_text_file(child):
                    continue
                try:
                    rel = child.resolve().relative_to(root).as_posix()
                except ValueError:
                    continue
                files[rel] = read_internal_repo_file_lines(child)
        return dict(sorted(files.items(), key=lambda item: item[0].lower()))

    def is_internal_repo_text_file(path: Path) -> bool:
        if path.name.lower().startswith("connector.config.json"):
            return False
        if path.name in INTERNAL_REPO_TEXT_NAMES:
            return True
        if path.suffix.lower() not in INTERNAL_REPO_TEXT_EXTENSIONS:
            return False
        try:
            return path.stat().st_size <= 240_000
        except OSError:
            return False

    def read_internal_repo_file_lines(path: Path, max_lines: int | None = None) -> List[str]:
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                text = path.read_text(encoding="gb18030", errors="replace")
        except OSError:
            return ["// 无法读取文件"]
        lines = text.splitlines()
        if max_lines and len(lines) > max_lines:
            return [*lines[:max_lines], f"... 文件较长，已截取前 {max_lines} 行"]
        return lines or [""]

    def infer_repo_language(files: Dict[str, List[str]]) -> str:
        names = list(files.keys())
        suffixes = [Path(name).suffix.lower() for name in names]
        if "package.json" in names or any(
            suffix in {".js", ".ts", ".vue", ".tsx", ".jsx"} for suffix in suffixes
        ):
            return "JavaScript/Vue"
        if any(suffix == ".py" for suffix in suffixes):
            return "Python"
        if any(suffix in {".ps1", ".bat"} for suffix in suffixes):
            return "Scripts"
        if any(suffix in {".md", ".txt"} for suffix in suffixes):
            return "Docs"
        return "Code"

    @app.post("/api/git/sync")
    async def git_sync(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        source = str(payload.get("url") or payload.get("source") or "").strip()
        requested_name = str(payload.get("name") or "").strip()
        if not source:
            raise HTTPException(status_code=400, detail="Git url or local path is required.")
        GENERATED_REPOS_ROOT.mkdir(parents=True, exist_ok=True)
        repo_name = safe_repo_name(requested_name or infer_repo_name(source))
        destination = (GENERATED_REPOS_ROOT / repo_name).resolve()
        if not str(destination).startswith(str(GENERATED_REPOS_ROOT.resolve())):
            raise HTTPException(status_code=400, detail="Invalid repository destination.")

        try:
            if destination.exists() and (destination / ".git").exists():
                command = ["git", "-C", str(destination), "pull", "--ff-only"]
                mode = "pull"
            elif destination.exists() and any(destination.iterdir()):
                raise HTTPException(
                    status_code=409, detail="Destination exists and is not an empty git repository."
                )
            else:
                command = ["git", "clone", source, str(destination)]
                mode = "clone"
            result = subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=120)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=500, detail="git executable was not found.") from exc
        except subprocess.TimeoutExpired as exc:
            raise HTTPException(status_code=504, detail="git command timed out.") from exc

        ok = result.returncode == 0
        if not ok:
            raise HTTPException(
                status_code=502,
                detail={
                    "message": "git command failed",
                    "stdout": result.stdout[-1200:],
                    "stderr": result.stderr[-1200:],
                },
            )
        delivery = register_imported_project_delivery(destination, repo_name, mode)
        store.record_task_log(None, "master", "Git Bridge", f"git_{mode}", source, str(destination))
        snapshot = runtime_snapshot()
        await broadcast({"kind": "snapshot", "data": snapshot})
        return {
            "ok": True,
            "mode": mode,
            "repo": repo_name,
            "path": str(destination),
            "delivery": delivery,
            "snapshot": snapshot,
            "stdout": result.stdout[-1200:],
            "stderr": result.stderr[-1200:],
        }

    def infer_repo_name(source: str) -> str:
        clean = source.rstrip("/\\")
        if clean.startswith("file://"):
            clean = clean[7:]
        name = Path(clean).name or "quantumflow-project"
        if name.endswith(".git"):
            name = name[:-4]
        return name
