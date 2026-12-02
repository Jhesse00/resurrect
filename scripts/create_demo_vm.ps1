param([Parameter(Mandatory)][string]$WindowsIso,
      [string]$BaseDirectory="$env:USERPROFILE\VirtualBox VMs",
      [string]$ReceiptPath='',
      [ValidatePattern('^[a-fA-F0-9]{64}$')][string]$ExpectedIsoSha256)
if (-not $ReceiptPath) { $ReceiptPath=Join-Path $PSScriptRoot '..\var\demo-vm.json' }
$ErrorActionPreference='Stop'
$vboxDir=if ($env:VBOX_MSI_INSTALL_PATH) { $env:VBOX_MSI_INSTALL_PATH } else { Join-Path $env:ProgramFiles 'Oracle\VirtualBox' }
$vbox=Join-Path $vboxDir 'VBoxManage.exe'
$iso=(Resolve-Path -LiteralPath $WindowsIso).Path
$name='Resurrect-Demo-W11'
function VBox([string[]]$Arguments) {
    $result=& $vbox @Arguments
    if ($LASTEXITCODE -ne 0) { throw "VBoxManage failed: $($Arguments[0])" }
    return $result
}
$existing=VBox @('list','vms')
if (($existing -join "`n") -match ('"'+[regex]::Escape($name)+'"')) { throw 'Dedicated demo VM already exists; refusing to overwrite it' }
if (Test-Path -LiteralPath (Join-Path $BaseDirectory $name)) { throw 'Dedicated VM directory already exists; refusing to reuse it' }
if (Test-Path -LiteralPath $ReceiptPath) { throw 'Provisioning receipt already exists; inspect the previous attempt before retrying' }
$isoHash=(Get-FileHash -LiteralPath $iso -Algorithm SHA256).Hash.ToLower()
if ($ExpectedIsoSha256 -and $isoHash -ne $ExpectedIsoSha256.ToLower()) { throw 'Windows ISO does not match its trusted source hash' }
$detected=VBox @('unattended','detect',"--iso=$iso",'--machine-readable')
if (($detected -join "`n") -notmatch 'Windows11_64') { throw 'VirtualBox did not identify Windows 11 x64 media; inspect compatibility before provisioning' }
$result=VBox @('createvm','--name',$name,'--ostype','Windows11_64','--basefolder',$BaseDirectory,'--register')
$vmId=[regex]::Match(($result -join "`n"),'UUID:\s+([0-9a-f-]+)').Groups[1].Value
if (-not $vmId) { throw 'Cannot identify newly created VM UUID' }
$diskPath=Join-Path (Join-Path $BaseDirectory $name) 'Windows.vdi'
New-Item -ItemType Directory -Path (Split-Path -Parent $ReceiptPath) -Force | Out-Null
$receipt=@{ vm_id=$vmId; name=$name; created_at=[DateTime]::UtcNow.ToString('o'); disk_path=$diskPath;
   windows_iso_sha256=$isoHash; recovery_dvd=@{controller='SATA';port=1;device=0}; provisioning_status='in_progress';
   detected_media=($detected -join "`n")
}
# Preserve the exact newly registered UUID even if a later setup command fails.
$receipt | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $ReceiptPath -Encoding UTF8
VBox @('modifyvm',$vmId,'--memory','6144','--cpus','2','--firmware','efi','--tpm-type','2.0','--graphicscontroller','vboxsvga','--vram','128','--nic1','nat','--nictype1','82540EM') | Out-Null
VBox @('modifynvram',$vmId,'inituefivarstore') | Out-Null
VBox @('modifynvram',$vmId,'enrollmssignatures') | Out-Null
VBox @('modifynvram',$vmId,'enrollorclpk') | Out-Null
VBox @('modifynvram',$vmId,'secureboot','--enable') | Out-Null
VBox @('createmedium','disk','--filename',$diskPath,'--size','81920','--format','VDI') | Out-Null
VBox @('storagectl',$vmId,'--name','SATA','--add','sata','--controller','IntelAhci') | Out-Null
VBox @('storageattach',$vmId,'--storagectl','SATA','--port','0','--device','0','--type','hdd','--medium',$diskPath) | Out-Null
VBox @('storageattach',$vmId,'--storagectl','SATA','--port','1','--device','0','--type','dvddrive','--medium',$iso) | Out-Null
$receipt.provisioning_status='vm_created_os_not_installed'
$receipt | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $ReceiptPath -Encoding UTF8
Write-Output "Created $name ($vmId). Complete Windows installation in VirtualBox, disable BitLocker, and capture the guest profile."
