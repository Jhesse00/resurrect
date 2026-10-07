param([Parameter(Mandatory)][string]$BridgeConfig,
      [Parameter(Mandatory)][string]$Certificate,
      [Parameter(Mandatory)][string]$PrivateKey,
      [string]$ClientCa)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$python=Join-Path $repo '.venv\Scripts\python.exe'
$serviceDirectory='C:\ProgramData\Resurrect'
New-Item -ItemType Directory -Path $serviceDirectory -Force | Out-Null
@{ python=$python; bridge_config=(Resolve-Path -LiteralPath $BridgeConfig).Path;
   cert=(Resolve-Path -LiteralPath $Certificate).Path; key=(Resolve-Path -LiteralPath $PrivateKey).Path;
   host='0.0.0.0'; port=9443; client_ca=$ClientCa; log_path=(Join-Path $serviceDirectory 'bridge.log')
} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $serviceDirectory 'service.json') -Encoding UTF8
& $python -m bridge.windows_service.service --startup auto install
if ($LASTEXITCODE -ne 0) { throw 'Service installation failed' }
Write-Output 'Service installed but not started. In Services, set ResurrectBridge Log On to the VirtualBox-owning account, then start it. Never leave it as LocalSystem.'
