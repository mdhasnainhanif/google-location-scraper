# Simple live follow (ASCII only). Prefer RUN_WATCH.bat.
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Write-Host "LIVE WATCH started. Ctrl+C stops watching only." -ForegroundColor Cyan
while ($true) {
    $name = @(docker ps --format "{{.Names}}" 2>$null | Where-Object {
        $_ -like "gmaps-pharm-*" -or $_ -like "gmaps-police-*" -or $_ -like "gmaps-vol-*"
    }) | Select-Object -First 1
    if ($name) {
        Write-Host ""
        Write-Host ("FOLLOWING {0} at {1}" -f $name, (Get-Date -Format "HH:mm:ss")) -ForegroundColor Green
        docker logs -f --tail 40 $name
        Write-Host ("{0} ended - switching..." -f $name) -ForegroundColor Yellow
        Start-Sleep -Seconds 5
    } else {
        Write-Host ("[{0}] waiting for next scraper..." -f (Get-Date -Format "HH:mm:ss")) -ForegroundColor DarkYellow
        Start-Sleep -Seconds 15
    }
}
