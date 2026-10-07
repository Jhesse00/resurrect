# Run inside healthy dedicated Windows VM before taking the powered-off baseline.
param([Parameter(Mandatory)][string]$OutputPath)
$ErrorActionPreference='Stop'
$windowsPartition = Get-Partition -DriveLetter $env:SystemDrive.TrimEnd(':')
$disk = Get-Disk -Number $windowsPartition.DiskNumber
if ($disk.PartitionStyle -ne 'GPT') { throw 'UEFI/GPT required' }
$efi = @(Get-Partition -DiskNumber $disk.Number | Where-Object { $_.GptType -eq '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}' })
if ($efi.Count -ne 1) { throw 'EFI partition not unique' }
$bitlocker = Get-BitLockerVolume -MountPoint $env:SystemDrive
if ($bitlocker.EncryptionPercentage -ne 0) { throw 'BitLocker must be fully decrypted' }
$windows = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToUniversalTime().ToString('o')
$profile = [ordered]@{
    disk=@{ disk_guid=$disk.Guid; windows_partition_guid=$windowsPartition.Guid; efi_partition_guid=$efi[0].Guid };
    windows_build="10.0.$($windows.CurrentBuildNumber).$($windows.UBR)";
    edition=$windows.EditionID; language=(Get-WinSystemLocale).Name; baseline_boot_id=$boot
}
if ($profile.language -ne 'en-US') { throw 'Initial qualified tooling requires English output (en-US)' }
$profile | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $OutputPath -Encoding UTF8
