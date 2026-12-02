$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
New-Item .local/development.stop -ItemType File -Force | Out-Null
for ($i=0; $i -lt 30; $i++) {
    $probe=New-Object Net.Sockets.TcpClient
    try { $probe.Connect('127.0.0.1',8443) } catch [Net.Sockets.SocketException] {} finally { $running=$probe.Connected; $probe.Dispose() }
    if (!$running) { break }
    Start-Sleep -Milliseconds 250
}
if ($running) { throw 'API still running. Database shutdown cancelled.' }
& .venv/Scripts/python.exe scripts/local.py stop-db
if ($LASTEXITCODE) { throw 'Could not stop the dedicated database.' }
Write-Output 'MASARA OS stopped.'
