function Resolve-QuantumFlowPython {
  param([Parameter(Mandatory = $true)][string]$Root)

  $venvPython = Join-Path $Root ".venv\Scripts\python.exe"
  if (Test-Path $venvPython) {
    & $venvPython -c "import sys" *> $null
    if ($LASTEXITCODE -eq 0) {
      & $venvPython -c "import cv2, ultralytics" *> $null
      if ($LASTEXITCODE -eq 0) {
        return $venvPython
      }
    }
  }

  $candidates = @()
  $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
  if ($pythonCommand) {
    $candidates += $pythonCommand.Source
  }
  $localPython = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
  if (Test-Path $localPython) {
    $candidates += $localPython
  }
  foreach ($name in @("python3.12.exe", "python3.11.exe")) {
    $candidate = Join-Path (Join-Path $HOME ".local\bin") $name
    if (Test-Path $candidate) {
      $candidates += $candidate
    }
  }

  foreach ($candidate in $candidates | Select-Object -Unique) {
    & $candidate -c "import sys" *> $null
    if ($LASTEXITCODE -ne 0) {
      continue
    }
    & $candidate -c "import cv2, ultralytics" *> $null
    if ($LASTEXITCODE -ne 0) {
      continue
    }
    $sitePackages = Join-Path $Root ".venv\Lib\site-packages"
    if (Test-Path $sitePackages) {
      $env:PYTHONPATH = if ($env:PYTHONPATH) {
        "$sitePackages;$env:PYTHONPATH"
      } else {
        $sitePackages
      }
    }
    return $candidate
  }

  throw "No usable Python interpreter found. Install Python 3.11+ and retry."
}

function Test-QuantumFlowPythonDependencies {
  param([Parameter(Mandatory = $true)][string]$Python)

  & $Python -c "import fastapi, uvicorn, pydantic, httpx, pytest" *> $null
  return $LASTEXITCODE -eq 0
}
