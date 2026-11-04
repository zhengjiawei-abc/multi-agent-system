from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .models import CommandResult, ExecutionPolicy
from .workspace import Workspace, WorkspaceViolation


class CommandPolicyError(PermissionError):
    pass


DENIED_COMMAND_PATTERNS = (
    r"\brm\s+(-[a-z]*r[a-z]*f[a-z]*|-[a-z]*f[a-z]*r[a-z]*)\s+/(?:\s|$)",
    r"\bdel\s+/[fsq].*\\",
    r"\bformat\s+[a-z]:",
    r"\bdiskpart\b",
    r"\bmkfs(?:\.\w+)?\b",
    r"\bdd\s+if=.*\bof=/dev/",
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bpoweroff\b",
    r":\(\)\s*\{\s*:\|:&\s*\};:",
)

SENSITIVE_PATH_PATTERNS = (
    r"(?:^|[\\/])\.ssh(?:[\\/]|$)",
    r"(?:^|[\\/])\.aws(?:[\\/]|$)",
    r"(?:^|[\\/])\.gnupg(?:[\\/]|$)",
    r"\bid_rsa\b",
    r"\bid_ed25519\b",
    r"(?:^|[\\/])credentials(?:\.json)?(?:[\\/]|$)",
    r"(?:^|[\\/])connector\.config\.json(?:[\\/]|$)",
    r"(?:^|[\\/])\.env(?:\.|$|[\\/])",
)


class CommandRunner:
    """Cross-platform CLI runner with workspace and process guardrails."""

    def __init__(self, workspace: Workspace, policy: ExecutionPolicy | None = None):
        self.workspace = workspace
        self.policy = policy or ExecutionPolicy.from_env(workspace.root)

    def run(
        self,
        command: str | Sequence[str],
        cwd: str | Path = ".",
        timeout: int | None = None,
        env: Mapping[str, Any] | None = None,
        shell: bool = False,
        shell_name: str | None = None,
    ) -> CommandResult:
        started = time.monotonic()
        cwd_path = self.workspace.resolve(cwd)
        if not cwd_path.exists():
            cwd_path.mkdir(parents=True, exist_ok=True)
        if not cwd_path.is_dir():
            raise WorkspaceViolation(f"Command cwd is not a directory: {cwd}")

        script = self._command_text(command)
        self._validate_script(script)

        if shell:
            if not self.policy.allow_shell:
                raise CommandPolicyError(
                    "Shell execution is disabled. Set QF_ALLOW_SHELL=1 to enable trusted shell mode."
                )
            argv = self._shell_argv(script, shell_name)
        else:
            argv = self._parse_argv(command)
            self._validate_executable(argv[0])

        effective_timeout = max(1, int(timeout or self.policy.timeout_seconds))
        try:
            process = subprocess.Popen(
                argv,
                cwd=str(cwd_path),
                env=self.policy.sanitized_env(env),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                start_new_session=os.name != "nt",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
        except FileNotFoundError as exc:
            return CommandResult(
                ok=False,
                command=argv,
                cwd=str(cwd_path),
                returncode=None,
                error=f"Executable not found: {argv[0]}",
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except OSError as exc:
            return CommandResult(
                ok=False,
                command=argv,
                cwd=str(cwd_path),
                returncode=None,
                error=str(exc),
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        timed_out = False
        try:
            stdout, stderr = process.communicate(timeout=effective_timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            self._terminate(process)
            stdout, stderr = process.communicate()

        output, truncated = self._truncate(
            "\n".join(part.strip() for part in (stdout, stderr) if part and part.strip())
        )
        return CommandResult(
            ok=(process.returncode == 0 and not timed_out),
            command=argv,
            cwd=str(cwd_path),
            returncode=process.returncode,
            stdout=stdout or "",
            stderr=stderr or "",
            output=output,
            duration_ms=int((time.monotonic() - started) * 1000),
            timed_out=timed_out,
            truncated=truncated,
            error=f"Command timed out after {effective_timeout}s" if timed_out else None,
        )

    def _command_text(self, command: str | Sequence[str]) -> str:
        if isinstance(command, str):
            return command.strip()
        if not command:
            raise ValueError("command cannot be empty")
        return subprocess.list2cmdline([str(item) for item in command])

    def _parse_argv(self, command: str | Sequence[str]) -> list[str]:
        if isinstance(command, str):
            if not command.strip():
                raise ValueError("command cannot be empty")
            argv = shlex.split(command, posix=os.name != "nt")
        else:
            argv = [str(item) for item in command]
        argv = [item.strip("\"'") if item.startswith("'") and item.endswith("'") else item for item in argv]
        if not argv:
            raise ValueError("command cannot be empty")
        return argv

    def _validate_script(self, script: str) -> None:
        lowered = script.lower()
        for pattern in DENIED_COMMAND_PATTERNS:
            if re.search(pattern, lowered):
                raise CommandPolicyError(f"Command blocked by destructive-command policy: {pattern}")
        for pattern in SENSITIVE_PATH_PATTERNS:
            if re.search(pattern, lowered):
                raise CommandPolicyError("Command references a protected credential path.")

    def _validate_executable(self, executable: str) -> None:
        name = Path(executable).name.lower()
        base = name[:-4] if name.endswith(".exe") else name
        allowlist = self.policy.allowed_executables
        if allowlist is not None and base not in allowlist:
            raise CommandPolicyError(
                f"Executable '{base}' is not in QF_COMMAND_ALLOWLIST. "
                "Add it explicitly or use a custom ExecutionPolicy."
            )

    def _shell_argv(self, script: str, shell_name: str | None) -> list[str]:
        requested = (shell_name or ("powershell" if os.name == "nt" else "bash")).lower()
        if os.name == "nt":
            if requested in {"cmd", "cmd.exe"}:
                return ["cmd.exe", "/d", "/s", "/c", script]
            executable = shutil.which("pwsh") or shutil.which("powershell") or "powershell.exe"
            return [executable, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script]
        if requested in {"sh", "bash"}:
            executable = shutil.which(requested) or f"/bin/{requested}"
            return [executable, "-lc", script]
        raise CommandPolicyError(f"Unsupported shell: {requested}")

    def _terminate(self, process: subprocess.Popen[str]) -> None:
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            else:
                os.killpg(process.pid, signal.SIGTERM)
        except (OSError, ProcessLookupError):
            pass
        try:
            process.kill()
        except OSError:
            pass

    def _truncate(self, output: str) -> tuple[str, bool]:
        text = output.strip()
        if len(text) <= self.policy.max_output_chars:
            return text, False
        keep = self.policy.max_output_chars
        return text[-keep:], True

    def which(self, executable: str) -> str | None:
        if os.name == "nt" and executable.lower() in {"npm", "npx", "pnpm", "yarn"}:
            return (
                shutil.which(f"{executable}.cmd")
                or shutil.which(executable)
                or shutil.which(f"{executable}.bat")
            )
        return shutil.which(executable)

    def capabilities(self) -> dict[str, Any]:
        tools = {
            name: self.which(name)
            for name in (
                "python",
                "python3",
                "node",
                "npm",
                "pnpm",
                "yarn",
                "git",
                "docker",
                "bash",
                "powershell",
                "pwsh",
                "cmd",
            )
        }
        return {
            "platform": os.name,
            "cwd": str(self.workspace.root),
            "shell_enabled": self.policy.allow_shell,
            "dependency_install_enabled": self.policy.allow_dependency_install,
            "timeout_seconds": self.policy.timeout_seconds,
            "executables": tools,
        }
