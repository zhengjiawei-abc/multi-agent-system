# QuantumFlow Executable Runtime

This document describes the rebuilt execution layer. The previous pipeline
treated generated text and syntax checks as completion. The new runtime treats
a task as complete only after generated files have been executed by a real
process and the verification result has been recorded.

## Architecture

```text
User / Bot / Project Room
          |
          v
Master Agent -> tool planning
          |
          v
Specialized Agent -> ToolCallingAgent
          |
          v
ToolRegistry
  +-- workspace.list/read/write
  +-- command.run
  +-- project.verify
  +-- vision.inspect/detect
          |
          v
ExecutionPolicy + CommandRunner
          |
          v
ProjectPipeline
  materialize -> overlay artifacts -> execute -> verify -> repair -> report
```

The old modules remain as compatibility adapters for existing HTTP clients and
the current desktop shell. New engineering work goes through
`quantumflow_core`, not through scattered `subprocess.run` calls in
`server.py`.

## Agent Tool Protocol

Every tool returns a serializable result:

```json
{
  "ok": true,
  "tool": "command.run",
  "data": {
    "returncode": 0,
    "output": "...",
    "duration_ms": 123
  },
  "error": null,
  "error_code": null,
  "duration_ms": 125
}
```

An agent plan is a bounded list of calls:

```json
{
  "actions": [
    {
      "tool": "workspace.write",
      "arguments": {
        "path": "generated_repos/demo/main.py",
        "content": "print('hello')\n"
      }
    },
    {
      "tool": "command.run",
      "arguments": {
        "command": ["python", "main.py"],
        "cwd": "generated_repos/demo"
      }
    }
  ]
}
```

`ToolCallingAgent` accepts a planner callable. The planner can be an LLM,
a deterministic workflow, or a human-approved action batch. Every call is
still validated and executed by the same registry.

## Command Execution

`CommandRunner` works on Windows and Linux:

- argv commands are the default and do not spawn an interactive shell;
- `bash -lc`, PowerShell, and `cmd.exe` are available in explicit shell mode;
- cwd must resolve inside the workspace;
- child processes receive a sanitized environment without API keys or tokens;
- timeouts terminate the process tree;
- output is bounded and returned as structured text;
- destructive system commands and credential paths are denied.

Shell mode is disabled by default:

```powershell
$env:QF_ALLOW_SHELL = "1"
```

This runner is a workflow guardrail, not a kernel security boundary. For
untrusted or multi-tenant execution, place it inside Docker, a VM, or another
OS-level sandbox.

Common development CLIs are enabled by default: Python, pytest, Node, npm,
pnpm, yarn, Git, Docker, Cargo, Go, Java, Maven, Gradle, .NET, GitHub CLI,
Terraform, kubectl, clouds CLIs, and database clients.

## Project Verification

`ProjectVerifier` detects project types and runs real checks:

- Python: `compileall`, `pytest`, and a FastAPI request-smoke subprocess;
- Node: bounded dependency install when enabled, build, test, or syntax check;
- static sites: JavaScript syntax checks;
- custom projects: commands declared in `quantumflow.project.json`.

Example custom manifest:

```json
{
  "verify": [
    {
      "name": "lint",
      "command": ["npm", "run", "lint"],
      "timeout": 60
    },
    {
      "name": "integration",
      "command": ["pytest", "-q"],
      "timeout": 120
    }
  ]
}
```

During collaborative coding, the project is materialized first, validated
agent artifacts are overlaid on the template, and then execution begins. If
the artifact overlay fails, the runtime restores the known-good project,
re-runs verification, and records the rejected artifacts. If the base project
still fails, the coding agent receives the execution log and may submit a
bounded repair patch.

## Vision

OpenCV handles image inspection and annotation. RapidOCR handles text
extraction. Ultralytics YOLO handles object detection with a local model:

```powershell
pip install -r requirements-vision.txt
pip install -r requirements-yolo.txt
$env:QF_YOLO_MODEL = "models/yolo11n.pt"
```

The vision tools are loaded lazily. Missing OpenCV or YOLO dependencies return
a structured capability error instead of breaking the rest of the service.
Remote model downloads are intentionally not implicit.

## Runtime API

```text
GET  /api/runtime/capabilities
GET  /api/runtime/tools
POST /api/runtime/tools/execute
POST /api/runtime/command
POST /api/runtime/verify
POST /api/runtime/vision/inspect
POST /api/runtime/vision/detect
POST /api/runtime/vision/ocr
POST /api/runtime/assets/upload
POST /api/runtime/agents/run
```

`POST /api/runtime/agents/run` accepts either an explicit `actions` array or a
goal, in which case the configured LLM produces a bounded tool plan.

The desktop war room exposes the same capabilities through a `Quick Launch`
task composer and an `Execution Console`. The console can run CLI commands,
verify projects, upload images, execute OCR, and run YOLO without going through
the API manually.

## CMD Launch

From the project root in `cmd.exe`:

```cmd
qflow
qflow open
qflow status
qflow stop
```

`qf.cmd` is the short alias:

```cmd
qf
qf open
qf status
```

No argument is equivalent to `open`: start the API if needed and launch the
Electron Agent Mesh desktop.

To install both launchers globally and add `%USERPROFILE%\.local\bin` to the
persistent user PATH:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_cmd_launchers.ps1
```

## DeepSeek Provider

All agents automatically inherit the current `cc-switch` provider. When it is
DeepSeek, QuantumFlow routes chat requests through the OpenAI-compatible
DeepSeek endpoint without printing or copying the key into generated code.

Optional overrides:

```text
QUANTUMFLOW_PROVIDER=deepseek
DEEPSEEK_API_KEY=...
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
```

Generated projects must remain runnable. Agent output goes through validation,
file materialization, project tests, and service smoke checks before a delivery
is marked ready. If generated code fails, the project pipeline restores the
known-good base or requests a bounded repair patch.

If every generated agent artifact is rejected after execution, the delivery is
marked failed even when the fallback template itself can run. This prevents a
template-only package from being reported as successful DeepSeek-generated
code.

## Environment

```text
QF_ALLOW_SHELL=0
QF_ALLOW_DEPENDENCY_INSTALL=1
QF_COMMAND_TIMEOUT_SECONDS=120
QF_MAX_OUTPUT_CHARS=24000
QF_COMMAND_ALLOWLIST=python,pytest,npm,git,docker,...
QF_AUTO_VERIFY_INSTALL=0
QF_PROJECT_VERIFY_TIMEOUT=90
QF_YOLO_MODEL=models/yolo11n.pt
```

`QF_AUTO_VERIFY_INSTALL=0` keeps background auto-coding from downloading
dependencies unexpectedly. The explicit verification endpoint and the runtime
UI can enable installation for a single bounded run.
