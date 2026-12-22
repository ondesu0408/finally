# Stop FinAlly and remove its container (Windows). The finally-data volume is kept.

docker container inspect finally *> $null
if ($LASTEXITCODE -eq 0) {
    docker stop finally | Out-Null
    docker rm finally | Out-Null
    Write-Host "FinAlly stopped. Your data is kept in the finally-data volume."
} else {
    Write-Host "FinAlly is not running."
}
