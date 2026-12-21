$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $root "scripts\resolve_python.ps1")

Set-Location -LiteralPath $root
$python = Resolve-QuantumFlowPython -Root $root
& $python -m uvicorn server:app --host 127.0.0.1 --port 8765
