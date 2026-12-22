# Start FinAlly in Docker (Windows). Restarts it if it is already running.
# Usage: start_windows.ps1 [-Build] [-NoOpen]
param([switch]$Build, [switch]$NoOpen)

$Root = Split-Path $PSScriptRoot -Parent
$EnvFile = Join-Path $Root ".env"
$Url = "http://localhost:8000"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host "Docker is not installed. Install Docker Desktop and try again."
    exit 1
}
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Docker is not running. Start Docker Desktop and try again."
    exit 1
}

if (-not (Test-Path $EnvFile)) {
    Write-Host "Missing .env. Create it with: Copy-Item .env.example .env"
    Write-Host "Then add your OPENROUTER_API_KEY and try again."
    exit 1
}

docker image inspect finally *> $null
if ($Build -or $LASTEXITCODE -ne 0) {
    docker build -t finally $Root
    if ($LASTEXITCODE -ne 0) { exit 1 }
}

& (Join-Path $PSScriptRoot "stop_windows.ps1") *> $null
docker run -d --name finally -v finally-data:/app/db -p 8000:8000 --env-file $EnvFile finally | Out-Null
if ($LASTEXITCODE -ne 0) { exit 1 }

Write-Host "Waiting for FinAlly to start..."
foreach ($i in 1..30) {
    try {
        Invoke-RestMethod "$Url/api/health" -TimeoutSec 2 | Out-Null
        Write-Host "FinAlly is running at $Url"
        if (-not $NoOpen) { Start-Process $Url }
        exit 0
    } catch {
        Start-Sleep -Seconds 1
    }
}

Write-Host "FinAlly did not become healthy. Container logs:"
docker logs --tail 50 finally
exit 1
