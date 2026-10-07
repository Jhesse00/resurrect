param([Parameter(Mandatory)][Guid]$DiskGuid,
      [Parameter(Mandatory)][Guid]$WindowsPartitionGuid,
      [Parameter(Mandatory)][Guid]$EfiPartitionGuid)
$ErrorActionPreference = 'Stop'
Import-Module Storage
$disks = @(Get-Disk | Where-Object { $_.PartitionStyle -eq 'GPT' -and [Guid]$_.Guid -eq $DiskGuid })
if ($disks.Count -ne 1) { throw 'Registered GPT disk not found uniquely' }
$disk = $disks[0]
$parts = @(Get-Partition -DiskNumber $disk.Number)
$windows = @($parts | Where-Object { [Guid]$_.Guid -eq $WindowsPartitionGuid })
$efi = @($parts | Where-Object { [Guid]$_.Guid -eq $EfiPartitionGuid -and $_.GptType -eq '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}' })
if ($windows.Count -ne 1 -or $efi.Count -ne 1) { throw 'Partition identity mismatch' }
if (-not $windows[0].DriveLetter) {
    if (Get-Volume -DriveLetter W -ErrorAction SilentlyContinue) { throw 'W already in use' }
    $windows[0] | Set-Partition -NewDriveLetter W
}
if (-not $efi[0].DriveLetter) {
    if (Get-Volume -DriveLetter S -ErrorAction SilentlyContinue) { throw 'S already in use' }
    $efi[0] | Set-Partition -NewDriveLetter S
}
$windows = Get-Partition -DiskNumber $disk.Number -PartitionNumber $windows[0].PartitionNumber
$efi = Get-Partition -DiskNumber $disk.Number -PartitionNumber $efi[0].PartitionNumber
$root = "$($windows.DriveLetter):\"
$efiRoot = "$($efi.DriveLetter):\"
if (-not (Test-Path -LiteralPath (Join-Path $root 'Windows\System32\config\SOFTWARE'))) { throw 'Windows hive missing or disk locked' }
# manage-bde must exist in qualified WinPE; lack of encryption evidence is an error.
$encryption = & manage-bde.exe -status $root
if ($LASTEXITCODE -ne 0) { throw 'Cannot determine BitLocker state' }
$encrypted = -not (($encryption -join "`n") -match 'Percentage Encrypted:\s+0[\.,]0%')
$installations = @(Get-Volume | Where-Object { $_.DriveLetter -and $_.DriveLetter -ne 'X' } | Where-Object {
    Test-Path -LiteralPath "$($_.DriveLetter):\Windows\System32\config\SOFTWARE"
})
[ordered]@{ disk_guid=$disk.Guid; windows_partition_guid=$windows.Guid; efi_partition_guid=$efi.Guid;
    windows_root=$root; efi_root=$efiRoot; encrypted=$encrypted; windows_installations=$installations.Count
} | ConvertTo-Json -Compress
