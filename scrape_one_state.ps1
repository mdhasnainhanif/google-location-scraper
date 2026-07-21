# scrape_one_state.ps1
# Force-scrape ONE state from usa_pharmacy_queries_by_state (or done folder).
# Run in YOUR local PowerShell (outside Cursor) to save Cursor credits.
#
# Examples:
#   .\scrape_one_state.ps1 -State AZ
#   .\scrape_one_state.ps1 -State AZ -Force
#   .\scrape_one_state.ps1 -State CA -Depth 15

param(
    [Parameter(Mandatory = $true)]
    [string]$State,

    [int]$Depth = 20,
    [int]$Concurrency = 2,
    [string]$Inactivity = "15m",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$abbr = $State.ToUpper()
$outDir = Join-Path $root "gmaps-output"
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

# Find query file in pending or done folders
$candidates = @(
    Get-ChildItem (Join-Path $root "usa_pharmacy_queries_by_state\$abbr`_*.txt") -ErrorAction SilentlyContinue
    Get-ChildItem (Join-Path $root "usa_pharmacy_queries_done\$abbr`_*.txt") -ErrorAction SilentlyContinue
)
$queryFile = $candidates | Select-Object -First 1
if (-not $queryFile) {
    Write-Host "ERROR: No query file found for state $abbr" -ForegroundColor Red
    Write-Host "Looked in usa_pharmacy_queries_by_state and usa_pharmacy_queries_done"
    exit 1
}

$outCsv = Join-Path $outDir "pharmacies-$abbr.csv"
$queryCount = @(Get-Content $queryFile.FullName | Where-Object { $_.Trim() -ne "" }).Count

Write-Host "State:       $abbr"
Write-Host "Queries:     $($queryFile.FullName)  ($queryCount lines)"
Write-Host "Output:      $outCsv"
Write-Host "Depth:       $Depth  Concurrency: $Concurrency"
Write-Host ""

if ((Test-Path $outCsv) -and -not $Force) {
    $n = @(Import-Csv $outCsv).Count
    Write-Host "Output already exists with $n rows." -ForegroundColor Yellow
    Write-Host "Re-run with -Force to overwrite, e.g.:"
    Write-Host "  .\scrape_one_state.ps1 -State $abbr -Force"
    exit 0
}

if (Test-Path $outCsv) {
    Remove-Item $outCsv -Force
}

docker info 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: Docker is not running." -ForegroundColor Red
    exit 1
}

Write-Host "Starting scrape... (leave this window open)"
docker run --rm --name "gmaps-$abbr" `
    -v "$($queryFile.FullName):/queries.txt:ro" `
    -v "${outDir}:/out" `
    google-maps-scraper:local `
    -input /queries.txt `
    -results "/out/pharmacies-$abbr.csv" `
    -depth $Depth `
    -c $Concurrency `
    -exit-on-inactivity $Inactivity

$code = $LASTEXITCODE
$rows = 0
if (Test-Path $outCsv) { $rows = @(Import-Csv $outCsv).Count }
Write-Host ""
Write-Host "DONE $abbr  exit=$code  rows=$rows" -ForegroundColor Green
Write-Host "Raw CSV: $outCsv"
Write-Host ""
Write-Host "Next (dedupe Place ID + filter Pharmacy/Drug store):"
Write-Host "  python postprocess_pharmacies.py `"$outCsv`""
