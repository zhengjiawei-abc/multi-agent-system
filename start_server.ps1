$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root "scripts\resolve_python.ps1")

if (-not (Test-Path (Join-Path $root ".venv"))) {
  python -m venv .venv
}

$python = Resolve-QuantumFlowPython -Root $root
if (-not (Test-QuantumFlowPythonDependencies -Python $python)) {
  & $python -m pip install -r (Join-Path $root "requirements.txt")
}
& $python -m uvicorn server:app --host 0.0.0.0 --port 8765
