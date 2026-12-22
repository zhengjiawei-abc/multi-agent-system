$ErrorActionPreference = "Stop"

# Share readiness checks with qflow.cmd; a listening port is not a login API.
$command = "desktop"
if ($args.Count -gt 0 -and $args[0] -in @("platform", "admin")) {
  $command = $args[0]
}
& (Join-Path $PSScriptRoot "qflow.ps1") -Command $command
