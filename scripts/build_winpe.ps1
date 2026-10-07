# Elevated Deployment and Imaging Tools PowerShell. Never downloads or redistributes Microsoft media.
param([Parameter(Mandatory)][string]$PythonRuntime,
      [Parameter(Mandatory)][string]$RecoveryConfig,
      [Parameter(Mandatory)][string]$CaCertificate,
      [Parameter(Mandatory)][string]$RepairWim,
      [Parameter(Mandatory)][string]$WorkDirectory,
      [Parameter(Mandatory)][string]$OutputIso,
      [string]$ClientCertificate,
      [string]$ClientPrivateKey)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$adk='C:\Program Files (x86)\Windows Kits\10\Assessment and Deployment Kit'
$pe=Join-Path $adk 'Windows Preinstallation Environment'
$tools=Join-Path $adk 'Deployment Tools'
$copyPe=Join-Path $pe 'copype.cmd'
$oc=Join-Path $pe 'amd64\WinPE_OCs'
$oscdimg=Join-Path $tools 'amd64\Oscdimg\oscdimg.exe'
$efi=Join-Path $tools 'amd64\Oscdimg\efisys_noprompt.bin'
if (-not (Test-Path -LiteralPath $efi)) { throw 'No qualified no-prompt EFI boot image found; install compatible ADK' }
foreach ($required in @($copyPe,$oscdimg,(Join-Path $PythonRuntime 'python.exe'),(Join-Path $PythonRuntime 'python312._pth'),$RecoveryConfig,$CaCertificate,$RepairWim)) {
    if (-not (Test-Path -LiteralPath $required)) { throw "Prerequisite missing: $required" }
}
if (Test-Path -LiteralPath $WorkDirectory) { throw 'Use a new WinPE work directory; existing paths are never deleted' }
& $copyPe amd64 $WorkDirectory
if ($LASTEXITCODE -ne 0) { throw 'copype failed; use an ADK deployment-tools environment' }
$mount=Join-Path $WorkDirectory 'mount'
$wim=Join-Path $WorkDirectory 'media\sources\boot.wim'
& dism.exe /Mount-Image "/ImageFile:$wim" /Index:1 "/MountDir:$mount"
if ($LASTEXITCODE -ne 0) { throw 'WinPE mount failed' }
$success=$false
try {
    foreach ($component in @('WinPE-WMI','WinPE-NetFX','WinPE-Scripting','WinPE-PowerShell','WinPE-StorageWMI','WinPE-DismCmdlets','WinPE-SecureStartup')) {
        & dism.exe "/Image:$mount" /Add-Package "/PackagePath:$(Join-Path $oc "$component.cab")"
        if ($LASTEXITCODE -ne 0) { throw "Cannot install $component" }
        $language=Join-Path $oc "en-us\${component}_en-us.cab"
        if (Test-Path -LiteralPath $language) {
            & dism.exe "/Image:$mount" /Add-Package "/PackagePath:$language"
            if ($LASTEXITCODE -ne 0) { throw "Cannot install $component language component" }
        }
    }
    $target=Join-Path $mount 'Resurrect'
    New-Item -ItemType Directory -Path $target | Out-Null
    Copy-Item -LiteralPath (Join-Path $repo 'shared'),(Join-Path $repo 'recovery_agent'),(Join-Path $repo 'bridge') -Destination $target -Recurse
    Copy-Item -LiteralPath (Join-Path $repo 'scripts\fault_lab.py') -Destination (Join-Path $target 'fault_lab.py')
    Copy-Item -LiteralPath $PythonRuntime -Destination (Join-Path $target 'python') -Recurse
    Copy-Item -LiteralPath $RecoveryConfig -Destination (Join-Path $target 'recovery.json')
    Copy-Item -LiteralPath $CaCertificate -Destination (Join-Path $target 'ca.pem')
    if ($ClientCertificate -or $ClientPrivateKey) {
        if (-not $ClientCertificate -or -not $ClientPrivateKey) { throw 'mTLS needs both client certificate and private key' }
        Copy-Item -LiteralPath $ClientCertificate -Destination (Join-Path $target 'client.pem')
        Copy-Item -LiteralPath $ClientPrivateKey -Destination (Join-Path $target 'client.key')
    }
    New-Item -ItemType Directory -Path (Join-Path $target 'logs') | Out-Null
    # The target interpreter must be 3.12 x64; native pydantic-core is installed from matching wheels.
    & (Join-Path $repo '.venv\Scripts\python.exe') -m pip install --target (Join-Path $target 'libs') -r (Join-Path $repo 'requirements-winpe.lock')
    if ($LASTEXITCODE -ne 0) { throw 'WinPE dependency installation failed' }
    @('python312.zip','.','..','..\libs','import site') | Set-Content -LiteralPath (Join-Path $target 'python\python312._pth') -Encoding ASCII
    $runtimeEvidence=& (Join-Path $target 'python\python.exe') -m recovery_agent.runtime
    if ($LASTEXITCODE -ne 0) { throw 'Embedded runtime/dependency packaging failed; WinPE image will not be committed' }
    $runtimeEvidence | Set-Content -LiteralPath (Join-Path $WorkDirectory 'runtime-packaging.json') -Encoding UTF8
    $config=Get-Content -LiteralPath (Join-Path $target 'recovery.json') -Raw | ConvertFrom-Json
    $config.ca_file='X:\Resurrect\ca.pem'
    if ($ClientCertificate) {
        $config.client_cert='X:\Resurrect\client.pem'
        $config.client_key='X:\Resurrect\client.key'
    }
    $config.log_dir='X:\Resurrect\logs'
    $config.repair_wim='OPTICAL:/ResurrectSources/repair.wim'
    $config.repair_wim_sha256=(Get-FileHash -LiteralPath $RepairWim -Algorithm SHA256).Hash.ToLower()
    $config | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $target 'recovery.json') -Encoding UTF8
    $sourceDirectory=Join-Path $WorkDirectory 'media\ResurrectSources'
    New-Item -ItemType Directory -Path $sourceDirectory | Out-Null
    Copy-Item -LiteralPath $RepairWim -Destination (Join-Path $sourceDirectory 'repair.wim')
    # Keep the trusted WIM on optical media, outside the RAM-backed WinPE image.
    @('wpeinit','cd /d X:\Resurrect','set RESURRECT_RECOVERY_CONFIG=X:\Resurrect\recovery.json',
      'X:\Resurrect\python\python.exe -m recovery_agent.main >> X:\Resurrect\logs\startup.log 2>&1') |
        Set-Content -LiteralPath (Join-Path $mount 'Windows\System32\startnet.cmd') -Encoding ASCII
    $success=$true
} finally {
    if ($success) {
        & dism.exe /Unmount-Image "/MountDir:$mount" /Commit
    } else {
        & dism.exe /Unmount-Image "/MountDir:$mount" /Discard
    }
    if ($LASTEXITCODE -ne 0) { throw 'WinPE unmount failed; recover the DISM mount before rebuilding' }
}
$media=Join-Path $WorkDirectory 'media'
& $oscdimg '-m' '-o' '-u2' '-udfver102' '-pEF' "-b$efi" $media $OutputIso
if ($LASTEXITCODE -ne 0) { throw 'ISO creation failed' }
Get-FileHash -LiteralPath $OutputIso -Algorithm SHA256
