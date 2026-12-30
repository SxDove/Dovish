$ErrorActionPreference = "Stop"

$port = 15432
$existing = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
if ($existing) {
    exit 0
}

$ssh = (Get-Command ssh.exe -ErrorAction Stop).Source
Start-Process -FilePath $ssh -ArgumentList @(
    "-N",
    "-o", "BatchMode=yes",
    "-o", "ConnectTimeout=10",
    "-o", "ServerAliveInterval=30",
    "-o", "ServerAliveCountMax=3",
    "-o", "ExitOnForwardFailure=yes",
    "dovish-cloud-db"
) -WindowStyle Hidden

for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Milliseconds 250
    if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
        exit 0
    }
}
throw "Dovish cloud database tunnel did not start on 127.0.0.1:$port"

