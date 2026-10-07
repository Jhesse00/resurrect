# Run inside the dedicated Windows VM, elevated.
param([Parameter(Mandatory)][string]$ConfigPath,
      [Parameter(Mandatory)][string]$CaCertificate,
      [string]$InstallDirectory='C:\ProgramData\Resurrect\Endpoint')
$ErrorActionPreference='Stop'
$config = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json
if (-not $config.controller_url.StartsWith('https://') -or $config.secret.Length -lt 32) { throw 'Invalid endpoint configuration' }
New-Item -ItemType Directory -Path $InstallDirectory -Force | Out-Null
Copy-Item -LiteralPath $ConfigPath -Destination (Join-Path $InstallDirectory 'config.json')
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'heartbeat.ps1') -Destination $InstallDirectory
New-Item -ItemType Directory -Path $config.probe_directory -Force | Out-Null
& icacls.exe $InstallDirectory /inheritance:r /grant:r 'SYSTEM:(OI)(CI)F' 'BUILTIN\Administrators:(OI)(CI)F'
if ($LASTEXITCODE -ne 0) { throw 'Cannot protect endpoint secrets' }
Import-Certificate -FilePath $CaCertificate -CertStoreLocation Cert:\LocalMachine\Root | Out-Null
$arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + (Join-Path $InstallDirectory 'heartbeat.ps1') + '" -ConfigPath "' + (Join-Path $InstallDirectory 'config.json') + '"'
$action=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arguments
$trigger=New-ScheduledTaskTrigger -AtStartup
$principal=New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$settings=New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'Resurrect Endpoint' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Start-ScheduledTask -TaskName 'Resurrect Endpoint'
