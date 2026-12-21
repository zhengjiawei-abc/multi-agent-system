function Test-QuantumFlowPythonDependencies {
  param([Parameter(Mandatory = $true)][string]$Python)
  # Optional OCR and detection packages are checked by the runtime tools.
  $ErrorActionPreference = "Continue"
  & $Python -c "import google.oauth2.id_token, google.auth.transport.requests, sys, fastapi, uvicorn, websockets, pydantic, httpx, pytest, langchain, langchain_openai; assert sys.version_info >= (3,11)" *> $null
  return $LASTEXITCODE -eq 0
}

function Resolve-QuantumFlowPython {
  param([Parameter(Mandatory = $true)][string]$Root, [switch]$NoInstall)
  $ErrorActionPreference = "Continue"
  $default = Join-Path $Root ".venv"
  $fallback = Join-Path $Root ".venv-qflow"
  $python = $null
  foreach ($dir in @($fallback, $default)) {
    $exe = Join-Path $dir "Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $exe)) { continue }
    if (Test-QuantumFlowPythonDependencies -Python $exe) { return $exe }
    & $exe -c "import sys, pip; assert sys.version_info >= (3,11)" *> $null
    if ($LASTEXITCODE -eq 0 -and -not $python) { $python = $exe }
  }
  if ($NoInstall) { throw "No ready QuantumFlow environment. Retry without -NoInstall." }
  if (-not $python) {
    $dir = if (Test-Path -LiteralPath $default) { $fallback } else { $default }
    if (Test-Path -LiteralPath $dir) { throw "Cannot use $dir. Repair the Python environment before retrying." }
    & python -c "import sys; assert sys.version_info >= (3,11)" *> $null
    if ($LASTEXITCODE -ne 0) { throw "Python 3.11+ is required." }
    & python -m venv $dir
    if ($LASTEXITCODE -ne 0) { throw "Failed to create $dir" }
    $python = Join-Path $dir "Scripts\python.exe"
  }
  & $python -m pip install -r (Join-Path $Root "requirements.txt") | Out-Host
  if ($LASTEXITCODE -ne 0 -or -not (Test-QuantumFlowPythonDependencies -Python $python)) {
    throw "Could not prepare runtime dependencies."
  }
  return $python
}
