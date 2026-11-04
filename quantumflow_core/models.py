from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping


DEFAULT_TIMEOUT_SECONDS = 120
DEFAULT_MAX_OUTPUT_CHARS = 24_000

SAFE_ENV_KEYS = {
    "APPDATA",
    "CI",
    "COMSPEC",
    "CONDA_PREFIX",
    "HOME",
    "LANG",
    "LC_ALL",
    "LOCALAPPDATA",
    "NODE_OPTIONS",
    "PATH",
    "PATHEXT",
    "PWD",
    "PYTHONIOENCODING",
    "PYTHONUTF8",
    "SYSTEMROOT",
    "TEMP",
    "TERM",
    "TMP",
    "USERPROFILE",
    "VIRTUAL_ENV",
    "WINDIR",
}

SECRET_ENV_MARKERS = ("TOKEN", "SECRET", "PASSWORD", "PASSWD", "API_KEY", "PRIVATE_KEY")

DEFAULT_EXECUTABLES = {
    "az",
    "bash",
    "cargo",
    "clang",
    "cmake",
    "cmd",
    "curl",
    "docker",
    "docker-compose",
    "dotnet",
    "eslint",
    "g++",
    "gcc",
    "gh",
    "git",
    "gcloud",
    "go",
    "gradle",
    "helm",
    "java",
    "javac",
    "jest",
    "kubectl",
    "make",
    "mvn",
    "mysql",
    "ninja",
    "node",
    "npm",
    "npx",
    "php",
    "pip",
    "pip3",
    "pnpm",
    "poetry",
    "powershell",
    "psql",
    "pwsh",
    "py",
    "pytest",
    "python",
    "python3",
    "redis-cli",
    "rg",
    "rustc",
    "sh",
    "sqlite3",
    "terraform",
    "tsc",
    "uv",
    "uvicorn",
    "vite",
    "vitest",
    "wget",
    "yarn",
}


@dataclass(frozen=True)
class ExecutionPolicy:
    """Process-level guardrails for one agent workspace.

    This is a workflow sandbox, not a kernel-level security boundary. Commands
    are confined to an allowed working directory, secrets are stripped from the
    child environment, and interactive shells are opt-in. Production use should
    put the same runner inside a container, VM, or OS sandbox.
    """

    workspace_root: Path
    allowed_roots: tuple[Path, ...] = field(default_factory=tuple)
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
    max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS
    allow_shell: bool = False
    allow_dependency_install: bool = True
    allowed_executables: frozenset[str] | None = frozenset(DEFAULT_EXECUTABLES)
    env_allowlist: frozenset[str] = frozenset(SAFE_ENV_KEYS)

    def __post_init__(self) -> None:
        root = Path(self.workspace_root).resolve()
        object.__setattr__(self, "workspace_root", root)
        roots = tuple(Path(item).resolve() for item in self.allowed_roots) or (root,)
        object.__setattr__(self, "allowed_roots", roots)

    @classmethod
    def from_env(cls, workspace_root: str | Path) -> "ExecutionPolicy":
        root = Path(workspace_root).resolve()
        allow_shell = os.getenv("QF_ALLOW_SHELL", "0").strip().lower() in {"1", "true", "yes", "on"}
        allow_install = os.getenv("QF_ALLOW_DEPENDENCY_INSTALL", "1").strip().lower() not in {
            "0",
            "false",
            "no",
            "off",
        }
        configured = os.getenv("QF_COMMAND_ALLOWLIST", "").strip()
        allowlist = (
            frozenset(item.strip().lower() for item in configured.split(",") if item.strip())
            if configured
            else frozenset(DEFAULT_EXECUTABLES)
        )
        return cls(
            workspace_root=root,
            timeout_seconds=int(os.getenv("QF_COMMAND_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS)),
            max_output_chars=int(os.getenv("QF_MAX_OUTPUT_CHARS", DEFAULT_MAX_OUTPUT_CHARS)),
            allow_shell=allow_shell,
            allow_dependency_install=allow_install,
            allowed_executables=allowlist,
        )

    def sanitized_env(self, overrides: Mapping[str, Any] | None = None) -> Dict[str, str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if key.upper() in self.env_allowlist
        }
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        for key, value in (overrides or {}).items():
            upper = str(key).upper()
            if any(marker in upper for marker in SECRET_ENV_MARKERS):
                raise ValueError(f"Secret-like environment variable is blocked: {key}")
            env[str(key)] = str(value)
        return env


@dataclass
class CommandResult:
    ok: bool
    command: list[str]
    cwd: str
    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    output: str = ""
    duration_ms: int = 0
    timed_out: bool = False
    truncated: bool = False
    error: str | None = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "command": self.command,
            "cwd": self.cwd,
            "returncode": self.returncode,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "output": self.output,
            "duration_ms": self.duration_ms,
            "timed_out": self.timed_out,
            "truncated": self.truncated,
            "error": self.error,
        }


@dataclass
class ToolResult:
    ok: bool
    tool: str
    data: Any = None
    error: str | None = None
    error_code: str | None = None
    duration_ms: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": self.ok,
            "tool": self.tool,
            "data": self.data,
            "error": self.error,
            "error_code": self.error_code,
            "duration_ms": self.duration_ms,
        }
