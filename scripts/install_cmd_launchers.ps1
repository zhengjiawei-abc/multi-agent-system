param(
  [switch]$SkipWindowsApps
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$qflowScript = Join-Path $projectRoot "qflow.ps1"
if (-not (Test-Path -LiteralPath $qflowScript)) {
  throw "qflow.ps1 not found at $qflowScript"
}
$projectName = Split-Path -Leaf $projectRoot
$launcherQflowScript = "%USERPROFILE%\$projectName\qflow.ps1"

$launcher = @"
@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$launcherQflowScript" %*
"@

$localBin = Join-Path $HOME ".local\bin"
New-Item -ItemType Directory -Force -Path $localBin | Out-Null

$targets = @($localBin)
if (-not $SkipWindowsApps) {
  $windowsApps = Join-Path $env:LOCALAPPDATA "Microsoft\WindowsApps"
  if (Test-Path -LiteralPath $windowsApps) {
    $targets += $windowsApps
  }
}

foreach ($directory in $targets | Select-Object -Unique) {
  foreach ($name in @("qflow.cmd", "qf.cmd")) {
    $target = Join-Path $directory $name
    Set-Content -LiteralPath $target -Value $launcher -Encoding ASCII
  }
}

$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
$entries = @($userPath -split ";" | Where-Object { $_ })
if ($entries -notcontains $localBin) {
  $nextPath = (($entries + $localBin) -join ";") + ";"
  [Environment]::SetEnvironmentVariable("Path", $nextPath, "User")
}

Write-Host "Installed qflow.cmd and qf.cmd"
Write-Host "Project: $projectRoot"
Write-Host "Persistent PATH entry: $localBin"
