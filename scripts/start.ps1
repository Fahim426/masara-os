$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
$python = Join-Path $pwd '.venv\Scripts\python.exe'
if (!(Test-Path $python)) { throw 'Install the locked dependencies using README.md first.' }
if (!(Test-Path frontend/dist/index.html)) { throw 'Build frontend first using npm run build.' }
$socket = New-Object Net.Sockets.TcpClient
try { $socket.Connect('127.0.0.1',8443) } catch [Net.Sockets.SocketException] {} finally { $inUse=$socket.Connected; $socket.Dispose() }
if ($inUse) { throw 'Port 8443 is already in use.' }
& $python scripts/local.py
if ($LASTEXITCODE) { throw 'Database setup failed.' }
$env:MASARA_ENV = 'development'
$server = Start-Process $python -ArgumentList 'scripts/serve.py' -WindowStyle Hidden -PassThru -RedirectStandardOutput .local/api.log -RedirectStandardError .local/api-error.log
& $python scripts/ready.py
if ($LASTEXITCODE -ne 0 -or $server.HasExited) { throw 'Local API failed readiness check.' }
Write-Output 'Local application: https://127.0.0.1:8443/admin/login'