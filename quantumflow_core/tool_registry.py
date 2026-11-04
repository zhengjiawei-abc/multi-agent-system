from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .command_runner import CommandRunner
from .models import ExecutionPolicy, ToolResult
from .verifier import ProjectVerifier
from .vision import VisionEngine
from .workspace import Workspace


@dataclass
class ToolDefinition:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[..., Any]
    risk: str = "workspace"

    def public(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
            "risk": self.risk,
        }


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        if not tool.name or tool.name in self._tools:
            raise ValueError(f"Invalid or duplicate tool name: {tool.name}")
        self._tools[tool.name] = tool

    def list_tools(self) -> list[dict[str, Any]]:
        return [tool.public() for tool in sorted(self._tools.values(), key=lambda item: item.name)]

    def execute(self, name: str, arguments: dict[str, Any] | None = None) -> ToolResult:
        started = time.monotonic()
        tool = self._tools.get(name)
        if not tool:
            return ToolResult(
                ok=False,
                tool=name,
                error=f"Unknown tool: {name}",
                error_code="unknown_tool",
            )
        if arguments is not None and not isinstance(arguments, dict):
            return ToolResult(
                ok=False,
                tool=name,
                error="Tool arguments must be an object.",
                error_code="invalid_arguments",
            )
        try:
            data = tool.handler(**(arguments or {}))
            return ToolResult(
                ok=True,
                tool=name,
                data=data,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except FileNotFoundError as exc:
            return ToolResult(
                ok=False,
                tool=name,
                error=str(exc),
                error_code="not_found",
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except PermissionError as exc:
            return ToolResult(
                ok=False,
                tool=name,
                error=str(exc),
                error_code="permission_denied",
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except (ValueError, RuntimeError) as exc:
            return ToolResult(
                ok=False,
                tool=name,
                error=str(exc),
                error_code="tool_error",
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:  # noqa: BLE001 - tool boundary
            return ToolResult(
                ok=False,
                tool=name,
                error=f"{type(exc).__name__}: {exc}",
                error_code="unexpected_error",
                duration_ms=int((time.monotonic() - started) * 1000),
            )


def build_default_registry(
    workspace: Workspace,
    policy: ExecutionPolicy | None = None,
    python_executable: str | None = None,
) -> ToolRegistry:
    policy = policy or ExecutionPolicy.from_env(workspace.root)
    runner = CommandRunner(workspace, policy)
    verifier = ProjectVerifier(workspace, runner, python_executable=python_executable)
    vision = VisionEngine(workspace.root)
    registry = ToolRegistry()

    registry.register(
        ToolDefinition(
            name="workspace.list",
            description="List files under a workspace-confined directory.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "default": "."},
                    "max_depth": {"type": "integer", "default": 3},
                },
            },
            handler=lambda path=".", max_depth=3: workspace.list_tree(
                path,
                max_depth=max(0, min(int(max_depth), 8)),
            ),
        )
    )
    registry.register(
        ToolDefinition(
            name="workspace.read",
            description="Read a UTF-8 text file inside the workspace.",
            input_schema={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            handler=lambda path: {"path": path, "content": workspace.read_text(path)},
        )
    )
    registry.register(
        ToolDefinition(
            name="workspace.write",
            description="Create or replace a UTF-8 text file inside the workspace.",
            input_schema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                    "overwrite": {"type": "boolean", "default": True},
                },
                "required": ["path", "content"],
            },
            handler=lambda path, content, overwrite=True: {
                "path": workspace.relative(workspace.write_text(path, content, overwrite=overwrite))
            },
        )
    )
    registry.register(
        ToolDefinition(
            name="command.run",
            description=(
                "Run a development CLI such as python, pytest, npm, pnpm, git, cargo, "
                "docker, make, gh, kubectl, or a configured business command."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "command": {
                        "oneOf": [
                            {"type": "string"},
                            {"type": "array", "items": {"type": "string"}},
                        ]
                    },
                    "cwd": {"type": "string", "default": "."},
                    "timeout": {"type": "integer"},
                    "shell": {"type": "boolean", "default": False},
                    "shell_name": {"type": "string"},
                    "env": {"type": "object"},
                },
                "required": ["command"],
            },
            handler=lambda command, cwd=".", timeout=None, shell=False, shell_name=None, env=None: runner.run(
                command,
                cwd=cwd,
                timeout=timeout,
                shell=shell,
                shell_name=shell_name,
                env=env,
            ).to_dict(),
            risk="process",
        )
    )
    registry.register(
        ToolDefinition(
            name="project.verify",
            description=(
                "Detect the project type, install bounded project dependencies when enabled, "
                "run build/tests/smoke requests, and report real execution results."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "project_path": {"type": "string"},
                    "allow_install": {"type": "boolean"},
                    "timeout": {"type": "integer"},
                },
                "required": ["project_path"],
            },
            handler=lambda project_path, allow_install=None, timeout=None: verifier.verify(
                project_path,
                allow_install=allow_install,
                timeout=timeout,
            ).to_dict(),
            risk="process",
        )
    )
    registry.register(
        ToolDefinition(
            name="vision.inspect",
            description="Inspect image dimensions, channels, and color statistics with OpenCV.",
            input_schema={
                "type": "object",
                "properties": {"image_path": {"type": "string"}},
                "required": ["image_path"],
            },
            handler=lambda image_path: vision.inspect_image(workspace.resolve(image_path)),
            risk="read",
        )
    )
    registry.register(
        ToolDefinition(
            name="vision.detect",
            description=(
                "Run a local YOLO model with Ultralytics, return detections, "
                "and optionally save an annotated image."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "image_path": {"type": "string"},
                    "model_path": {"type": "string"},
                    "confidence": {"type": "number", "default": 0.25},
                    "save_annotated": {"type": "boolean", "default": True},
                },
                "required": ["image_path"],
            },
            handler=lambda image_path, model_path=None, confidence=0.25, save_annotated=True: (
                vision.detect_image(
                    workspace.resolve(image_path),
                    model_path=model_path,
                    confidence=float(confidence),
                    save_annotated=bool(save_annotated),
                )
            ),
            risk="model",
        )
    )
    registry.register(
        ToolDefinition(
            name="vision.ocr",
            description=(
                "Extract text and line-level confidence from an image using "
                "RapidOCR or PaddleOCR when available."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "image_path": {"type": "string"},
                    "min_confidence": {"type": "number", "default": 0.5},
                    "language": {"type": "string", "default": "auto"},
                },
                "required": ["image_path"],
            },
            handler=lambda image_path, min_confidence=0.5, language="auto": vision.ocr_image(
                workspace.resolve(image_path),
                min_confidence=float(min_confidence),
                language=str(language),
            ),
            risk="model",
        )
    )
    return registry
