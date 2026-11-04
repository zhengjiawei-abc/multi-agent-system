from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Iterable, List


class WorkspaceViolation(ValueError):
    pass


class Workspace:
    """A workspace-confined file API used by agent tools."""

    EXCLUDED_PARTS = {
        ".git",
        ".venv",
        ".aws",
        ".gnupg",
        ".ssh",
        ".agents",
        ".codex",
        "__pycache__",
        "node_modules",
        ".pytest_cache",
        ".mypy_cache",
    }
    PROTECTED_NAMES = {
        ".env",
        "connector.config.json",
        "id_ed25519",
        "id_rsa",
    }

    def __init__(self, root: str | Path, allowed_roots: Iterable[str | Path] | None = None):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        roots = tuple(Path(item).resolve() for item in (allowed_roots or (self.root,)))
        self.allowed_roots = roots or (self.root,)

    @staticmethod
    def _is_relative_to(path: Path, root: Path) -> bool:
        try:
            path.relative_to(root)
            return True
        except ValueError:
            return False

    def resolve(self, relative_path: str | Path) -> Path:
        raw = str(relative_path or "").strip()
        if not raw:
            raise WorkspaceViolation("A workspace-relative path is required.")
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        resolved = candidate.resolve(strict=False)
        if not any(self._is_relative_to(resolved, root) for root in self.allowed_roots):
            raise WorkspaceViolation(f"Path escapes the workspace: {raw}")
        if any(part in self.EXCLUDED_PARTS for part in resolved.parts):
            raise WorkspaceViolation(f"Path is in a protected workspace area: {raw}")
        if resolved.name in self.PROTECTED_NAMES:
            raise WorkspaceViolation(f"Path is protected by the workspace policy: {raw}")
        return resolved

    def relative(self, path: Path) -> str:
        resolved = path.resolve(strict=False)
        for root in self.allowed_roots:
            if self._is_relative_to(resolved, root):
                return resolved.relative_to(root).as_posix()
        raise WorkspaceViolation(f"Path is outside the workspace: {path}")

    def read_text(self, relative_path: str | Path, max_bytes: int = 2_000_000) -> str:
        path = self.resolve(relative_path)
        if not path.is_file():
            raise FileNotFoundError(str(path))
        size = path.stat().st_size
        if size > max_bytes:
            raise WorkspaceViolation(f"File is too large to read ({size} bytes).")
        return path.read_text(encoding="utf-8", errors="replace")

    def write_text(
        self,
        relative_path: str | Path,
        content: str,
        overwrite: bool = True,
    ) -> Path:
        if not isinstance(content, str):
            raise TypeError("content must be text")
        if len(content.encode("utf-8")) > 4_000_000:
            raise WorkspaceViolation("File exceeds the 4 MB tool write limit.")
        path = self.resolve(relative_path)
        if path.exists() and not overwrite:
            raise FileExistsError(str(path))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def list_tree(
        self,
        relative_path: str | Path = ".",
        max_depth: int = 3,
        max_entries: int = 500,
    ) -> List[dict]:
        base = self.resolve(relative_path)
        if not base.exists():
            raise FileNotFoundError(str(base))
        if not base.is_dir():
            return [self._entry(base)]
        entries: List[dict] = []
        base_depth = len(base.parts)
        for current, dirnames, filenames in os.walk(base):
            current_path = Path(current)
            depth = len(current_path.parts) - base_depth
            dirnames[:] = sorted(
                name for name in dirnames if name not in self.EXCLUDED_PARTS and depth < max_depth
            )
            for name in sorted(filenames):
                path = current_path / name
                entries.append(self._entry(path))
                if len(entries) >= max_entries:
                    return entries
            if depth >= max_depth:
                dirnames[:] = []
        return entries

    def materialize(self, root_relative: str | Path, files: dict[str, str]) -> Path:
        root = self.resolve(root_relative)
        if root.exists():
            if root.is_dir():
                shutil.rmtree(root)
            else:
                root.unlink()
        root.mkdir(parents=True, exist_ok=True)
        for relative, content in files.items():
            clean = Path(str(relative).replace("\\", "/"))
            if clean.is_absolute() or ".." in clean.parts:
                raise WorkspaceViolation(f"Unsafe project file path: {relative}")
            target = (root / clean).resolve(strict=False)
            if not self._is_relative_to(target, root):
                raise WorkspaceViolation(f"Project file escapes target: {relative}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return root

    def _entry(self, path: Path) -> dict:
        try:
            stat = path.stat()
        except OSError:
            stat = None
        return {
            "path": self.relative(path),
            "name": path.name,
            "kind": "directory" if path.is_dir() else "file",
            "size": stat.st_size if stat and path.is_file() else None,
            "modified": stat.st_mtime if stat else None,
        }
