# Elevated Deployment and Imaging Tools PowerShell. Never downloads or redistributes Microsoft media.
param([Parameter(Mandatory)][string]$PythonRuntime,
      [string]$RecoveryConfig,
      [string]$CaCertificate,
      [string]$RepairWim,
      [Parameter(Mandatory)][string]$WorkDirectory,
      [Parameter(Mandatory)][string]$OutputIso,
      [string]$ClientCertificate,
      [string]$ClientPrivateKey,
      [string]$ServicedBaseWim,
      [ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ServicedBaseSha256,
      [switch]$RuntimeProbeOnly)
$ErrorActionPreference='Stop'
$WorkDirectory=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($WorkDirectory)
$OutputIso=$ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputIso)
if ($RuntimeProbeOnly) {
    if ($RecoveryConfig -or $CaCertificate -or $RepairWim -or $ClientCertificate -or $ClientPrivateKey -or $ServicedBaseWim -or $ServicedBaseSha256) {
        throw 'Runtime probe image accepts no credentials or repair source; build the full recovery image separately'
    }
} elseif (-not $RecoveryConfig -or -not $CaCertificate -or -not $RepairWim) {
    throw 'Full recovery image requires RecoveryConfig, CaCertificate and RepairWim'
}
if ([bool]$ServicedBaseWim -ne [bool]$ServicedBaseSha256) { throw 'Pre-serviced base requires both a WIM and its observed SHA256' }
if ($ServicedBaseWim) {
    if ((Get-FileHash -LiteralPath $ServicedBaseWim -Algorithm SHA256).Hash -ne $ServicedBaseSha256) {
        throw 'Pre-serviced base WIM hash mismatch'
    }
}
$repo=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
# ADK records its real root in KitsRoot10 (same lookup as ADK's DandISetEnv.bat).
$kits=(Get-ItemProperty 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows Kits\Installed Roots' -ErrorAction SilentlyContinue).KitsRoot10
if (-not $kits) { $kits=Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10' }
$adk=Join-Path $kits 'Assessment and Deployment Kit'
$pe=Join-Path $adk 'Windows Preinstallation Environment'
$tools=Join-Path $adk 'Deployment Tools'
$copyPe=Join-Path $pe 'copype.cmd'
$oc=Join-Path $pe 'amd64\WinPE_OCs'
$oscdimg=Join-Path $tools 'amd64\Oscdimg\oscdimg.exe'
$efi=Join-Path $tools 'amd64\Oscdimg\efisys_noprompt.bin'
$dism=Join-Path $tools 'amd64\DISM\dism.exe'
# copype consumes these vendor variables; use the installed x64 toolchain explicitly.
$env:WinPERoot=$pe
$env:OSCDImgRoot=Join-Path $tools 'amd64\Oscdimg'
$env:DISMRoot=Join-Path $tools 'amd64\DISM'
if (-not (Test-Path -LiteralPath $efi)) { throw 'No qualified no-prompt EFI boot image found; install compatible ADK' }
$requiredPaths=@($copyPe,$oscdimg,$dism,(Join-Path $PythonRuntime 'python.exe'),(Join-Path $PythonRuntime 'python312._pth'))
if (-not $RuntimeProbeOnly) { $requiredPaths+=@($RecoveryConfig,$CaCertificate,$RepairWim) }
foreach ($required in $requiredPaths) {
    if (-not (Test-Path -LiteralPath $required)) { throw "Prerequisite missing: $required" }
}
if (Test-Path -LiteralPath $WorkDirectory) { throw 'Use a new WinPE work directory; existing paths are never deleted' }
if (Test-Path -LiteralPath $OutputIso) { throw 'Output ISO already exists; existing media is never overwritten' }
& $copyPe amd64 $WorkDirectory
if ($LASTEXITCODE -ne 0) { throw 'copype failed; use an ADK deployment-tools environment' }
$mount=Join-Path $WorkDirectory 'mount'
$wim=Join-Path $WorkDirectory 'media\sources\boot.wim'
if ($ServicedBaseWim) { Copy-Item -LiteralPath $ServicedBaseWim -Destination $wim -Force }
& $dism /Mount-Image "/ImageFile:$wim" /Index:1 "/MountDir:$mount"
if ($LASTEXITCODE -ne 0) { throw 'WinPE mount failed' }
$success=$false
try {
    $components=@('WinPE-WMI','WinPE-NetFX','WinPE-Scripting','WinPE-PowerShell','WinPE-StorageWMI','WinPE-DismCmdlets','WinPE-SecureStartup')
    if ($RuntimeProbeOnly) { $components=@() }
    foreach ($component in $components) {
        if ($ServicedBaseWim) {
            # Bootstrap input only: actual WinPE startup and disk tools still require qualification.
            $packages=Join-Path $mount 'Windows\servicing\Packages'
            foreach ($identity in @("${component}-Package~*~amd64~~*.mum", "${component}-Package~*~amd64~en-US~*.mum")) {
                if (-not (Get-ChildItem -LiteralPath $packages -Filter $identity -File)) { throw "Pre-serviced image lacks $component package artifacts" }
            }
            continue
        }
        & $dism "/Image:$mount" /Add-Package "/PackagePath:$(Join-Path $oc "$component.cab")"
        if ($LASTEXITCODE -ne 0) { throw "Cannot install $component" }
        $language=Join-Path $oc "en-us\${component}_en-us.cab"
        if (Test-Path -LiteralPath $language) {
            & $dism "/Image:$mount" /Add-Package "/PackagePath:$language"
            if ($LASTEXITCODE -ne 0) { throw "Cannot install $component language component" }
        }
    }
    $target=Join-Path $mount 'Resurrect'
    if (Test-Path -LiteralPath $target) {
        $resolvedTarget=(Resolve-Path -LiteralPath $target).Path
        $resolvedMount=(Resolve-Path -LiteralPath $mount).Path
        if ($resolvedTarget -ne (Join-Path $resolvedMount 'Resurrect') -or ((Get-Item -LiteralPath $target).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Refusing to replace packaged files outside the mounted image'
        }
        # ponytail: DISM-mounted files carry IO_REPARSE_TAG_WIM (0x80000008). Only name-surrogate tags (symlink, junction, mount point) can redirect the delete outside the image. One fsutil call per item is slow on ~1k files; switch to DeviceIoControl if build time matters.
        foreach ($item in (Get-ChildItem -LiteralPath $resolvedTarget -Recurse -Force -Attributes ReparsePoint)) {
            $tag=(& fsutil reparsepoint query $item.FullName) | Select-String 'Reparse Tag Value\s*:\s*0x([0-9a-fA-F]+)' | Select-Object -First 1
            if (-not $tag -or ([Convert]::ToUInt32($tag.Matches[0].Groups[1].Value,16) -band 0x20000000)) {
                throw "Refusing to replace packaged files containing link reparse points: $($item.FullName)"
            }
        }
        Remove-Item -LiteralPath $resolvedTarget -Recurse -Force
    }
    New-Item -ItemType Directory -Path $target | Out-Null
    Copy-Item -LiteralPath (Join-Path $repo 'shared'),(Join-Path $repo 'recovery_agent'),(Join-Path $repo 'bridge') -Destination $target -Recurse
    Copy-Item -LiteralPath (Join-Path $repo 'scripts\fault_lab.py') -Destination (Join-Path $target 'fault_lab.py')
    Copy-Item -LiteralPath $PythonRuntime -Destination (Join-Path $target 'python') -Recurse
    if (-not $RuntimeProbeOnly) {
        Copy-Item -LiteralPath $RecoveryConfig -Destination (Join-Path $target 'recovery.json')
        Copy-Item -LiteralPath $CaCertificate -Destination (Join-Path $target 'ca.pem')
    }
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
    if ($RuntimeProbeOnly) {
        # This image neither polls the bridge nor offers recovery operations.
        @('wpeinit','cd /d X:\Resurrect',
          'X:\Resurrect\python\python.exe -m recovery_agent.runtime > X:\Resurrect\logs\runtime-probe.json 2>&1',
          'if errorlevel 1 (echo RESURRECT WINPE RUNTIME FAIL) else (echo RESURRECT WINPE RUNTIME PASS)',
          'type X:\Resurrect\logs\runtime-probe.json') |
            Set-Content -LiteralPath (Join-Path $mount 'Windows\System32\startnet.cmd') -Encoding ASCII
    } else {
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
    }
    $success=$true
} finally {
    if ($success) {
        & $dism /Unmount-Image "/MountDir:$mount" /Commit
    } else {
        & $dism /Unmount-Image "/MountDir:$mount" /Discard
    }
    if ($LASTEXITCODE -ne 0) { throw 'WinPE unmount failed; recover the DISM mount before rebuilding' }
}
$media=Join-Path $WorkDirectory 'media'
& $oscdimg '-m' '-o' '-u2' '-udfver102' '-pEF' "-b$efi" $media $OutputIso
if ($LASTEXITCODE -ne 0) { throw 'ISO creation failed' }
Get-FileHash -LiteralPath $OutputIso -Algorithm SHA256
