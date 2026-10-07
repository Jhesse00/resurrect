param([string]$WindowsIso)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Push-Location $repo
try {
    & (Join-Path $repo '.venv\Scripts\python.exe') -m scripts.preflight
    if ($LASTEXITCODE -ne 0) { throw 'Lab prerequisites are missing; follow docs/setup.md' }
    if ($WindowsIso) { & (Join-Path $PSScriptRoot 'create_demo_vm.ps1') -WindowsIso $WindowsIso }
    Write-Output 'Follow docs/qualification.md. This script does not mark any recovery case successful.'
} finally { Pop-Location }
