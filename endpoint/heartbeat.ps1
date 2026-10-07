param([Parameter(Mandatory)][string]$ConfigPath)
$ErrorActionPreference = 'Stop'
$config = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json
if (-not $config.controller_url.StartsWith('https://')) { throw 'HTTPS required' }
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$bootTime = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToUniversalTime()
$bootId = $bootTime.ToString('o')
$sequencePath = Join-Path (Split-Path -Parent $ConfigPath) 'sequence.json'
$sequence = 0
if (Test-Path -LiteralPath $sequencePath) {
    $saved = Get-Content -LiteralPath $sequencePath -Raw | ConvertFrom-Json
    if ($saved.boot_id -eq $bootId) { $sequence = [long]$saved.sequence + 1 }
}
$verification = $null
$verified = $null

function Invoke-SignedPost([string]$Target, [object]$Payload) {
    $body = $Payload | ConvertTo-Json -Depth 10 -Compress
    $bytes = [Text.Encoding]::UTF8.GetBytes($body)
    $sha = [Security.Cryptography.SHA256]::Create()
    $bodyHash = -join ($sha.ComputeHash($bytes) | ForEach-Object { $_.ToString('x2') })
    $timestamp = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds().ToString()
    $nonce = [Guid]::NewGuid().ToString('N')
    $canonical = "POST`n$Target`n$timestamp`n$nonce`n$bodyHash"
    $hmac = New-Object Security.Cryptography.HMACSHA256
    $hmac.Key = [Text.Encoding]::UTF8.GetBytes($config.secret)
    $signature = -join ($hmac.ComputeHash([Text.Encoding]::UTF8.GetBytes($canonical)) | ForEach-Object { $_.ToString('x2') })
    $headers = @{ 'X-Key-Id'=$config.key_id; 'X-Timestamp'=$timestamp; 'X-Nonce'=$nonce; 'X-Signature'=$signature }
    $options = @{ Uri=($config.controller_url.TrimEnd('/') + $Target); Method='Post'; Headers=$headers;
                  Body=$bytes; ContentType='application/json'; TimeoutSec=25; UseBasicParsing=$true }
    if ($config.client_certificate_thumbprint) {
        $options.Certificate = Get-Item -LiteralPath "Cert:\LocalMachine\My\$($config.client_certificate_thumbprint)"
    }
    Invoke-RestMethod @options
}

function Test-EndpointHealth {
    $servicesHealthy = $true
    $details = @{}
    $os = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    $details['windows_build'] = "10.0.$($os.CurrentBuildNumber).$($os.UBR)"
    foreach ($serviceName in $config.required_services) {
        $service = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
        $healthy = $service -and $service.Status -eq 'Running'
        if (-not $healthy) { $servicesHealthy = $false }
        $details["service:$serviceName"] = if ($service) { $service.Status.ToString() } else { 'missing' }
    }
    $writable = $false
    $probe = Join-Path $config.probe_directory ('probe-' + [Guid]::NewGuid().ToString('N') + '.txt')
    try {
        [IO.File]::WriteAllText($probe, 'resurrect verification')
        $writable = [IO.File]::ReadAllText($probe) -eq 'resurrect verification'
    } finally {
        if (Test-Path -LiteralPath $probe) { Remove-Item -LiteralPath $probe }
    }
    return @{ required_services=[bool]$servicesHealthy; storage_writable=[bool]$writable; details=$details;
              system_integrity=$null; servicing_clear=$null; check_id=$null; checked_at=$null }
}

function Invoke-Verification([object]$Challenge) {
    $stdout = Join-Path $config.probe_directory 'sfc-verify.txt'
    $stderr = Join-Path $config.probe_directory 'sfc-verify-error.txt'
    $process = Start-Process -FilePath "$env:SystemRoot\System32\sfc.exe" -ArgumentList '/verifyonly' -PassThru -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    if (-not $process.WaitForExit(300000)) { $process.Kill(); throw 'SFC verification timeout' }
    $text = (Get-Content -LiteralPath $stdout -Raw) -replace "`0", ''
    $integrity = $process.ExitCode -eq 0 -and $text -match 'did not find any integrity violations'
    $pending = (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') -or
               (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired') -or
               (Test-Path -LiteralPath "$env:SystemRoot\WinSxS\pending.xml")
    return @{ check_id=$Challenge.check_id; checked_at=[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()/1000.0;
              system_integrity=[bool]$integrity; servicing_clear=[bool](-not $pending) }
}

while ($true) {
    try {
        if ($verification -and (-not $verified -or $verified.check_id -ne $verification.check_id)) {
            $verified = Invoke-Verification $verification
        }
        $health = Test-EndpointHealth
        if ($verification -and $verified) {
            foreach ($field in @('check_id','checked_at','system_integrity','servicing_clear')) { $health[$field] = $verified[$field] }
        }
        $payload = @{ device_id=$config.device_id; boot_id=$bootId; sequence=$sequence;
                      uptime_seconds=([DateTime]::UtcNow-$bootTime).TotalSeconds; agent_version='0.1.0'; health=$health }
        # Persist the sequence before sending, including unsuccessful attempts.
        @{ boot_id=$bootId; sequence=$sequence } | ConvertTo-Json -Compress | Set-Content -LiteralPath $sequencePath -Encoding UTF8
        $sequence++
        $response = Invoke-SignedPost '/v1/heartbeats' $payload
        $verification = $response.verification
        if (-not $verification) { $verified = $null }
    } catch {
        $message = $_.Exception.Message
        Add-Content -LiteralPath (Join-Path $config.probe_directory 'endpoint.log') -Value "$([DateTime]::UtcNow.ToString('o')) $message"
    }
    Start-Sleep -Seconds 10
}
