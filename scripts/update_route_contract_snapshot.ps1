param(
  [switch]$Check
)

$ErrorActionPreference = 'Stop'

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptDir

Set-Location $repoRoot

$args = @('scripts/update_route_contract_snapshot.py')
if ($Check) {
  $args += '--check'
}

python @args
