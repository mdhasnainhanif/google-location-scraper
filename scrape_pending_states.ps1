# scrape_pending_states.ps1
# Run in YOUR Windows PowerShell / Terminal (NOT Cursor) to save credits.
#
# Goal: AR/AL-style coverage - every county in every pending state, high depth,
# then Place ID dedupe + Pharmacy/Drug store filter.
#
# Skips AL/AR/AZ (already good). Re-run thin states with:
#   .\scrape_force_states.ps1 -States AK,CO,CT,DE
# Re-run any one state with:
#   .\scrape_one_state.ps1 -State XX -Force

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$outDir = Join-Path $root "gmaps-output"
$cleanDir = Join-Path $outDir "cleaned"
$queryDir = Join-Path $root "usa_pharmacy_queries_by_state"
$log = Join-Path $outDir "scrape-pending-states.log"
$skip = @("AL", "AR", "AZ")  # good coverage already (AK/CO/CT/DE need ZIP force redo)

# High coverage settings (same spirit as AR/AL deep scrape)
$Depth = 20
$Concurrency = 2
$Inactivity = "15m"

New-Item -ItemType Directory -Force -Path $outDir, $cleanDir | Out-Null

function Write-Log([string]$msg) {
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $msg"
    Write-Host $line
    Add-Content -Path $log -Value $line
}

Write-Log "=== Pending states scrape started (depth=$Depth) ==="
Write-Log "Project: $root"
Write-Log "Skip states: $($skip -join ', ')"
Write-Log "Mode: county-by-county (ZIP overlays used where configured, e.g. AZ)"

docker info 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: Docker is not running. Start Docker Desktop first." -ForegroundColor Red
    exit 1
}

$files = Get-ChildItem (Join-Path $queryDir "*.txt") | Sort-Object Name
if (-not $files) {
    Write-Log "No pending .txt files in $queryDir"
    exit 0
}

$total = $files.Count
$i = 0

foreach ($f in $files) {
    $i++
    $abbr = ($f.BaseName -split "_")[0].ToUpper()
    $outCsv = Join-Path $outDir "pharmacies-$abbr.csv"
    $cleanCsv = Join-Path $cleanDir "pharmacies-$abbr-clean.csv"
    $qCount = @(Get-Content $f.FullName | Where-Object { $_.Trim() -ne "" }).Count

    if ($skip -contains $abbr) {
        Write-Log "[$i/$total] SKIP $abbr (completed list)"
        continue
    }

    if (Test-Path $outCsv) {
        $existing = @(Import-Csv $outCsv -ErrorAction SilentlyContinue).Count
        if ($existing -gt 0) {
            Write-Log "[$i/$total] SKIP $abbr (already has $existing rows - use scrape_one_state.ps1 -Force to redo)"
            continue
        }
    }

    Write-Log "[$i/$total] START $abbr  queries=$qCount  -> pharmacies-$abbr.csv"

    docker run --rm --name "gmaps-$abbr" `
        -v "$($f.FullName):/queries.txt:ro" `
        -v "${outDir}:/out" `
        google-maps-scraper:local `
        -input /queries.txt `
        -results "/out/pharmacies-$abbr.csv" `
        -depth $Depth `
        -c $Concurrency `
        -exit-on-inactivity $Inactivity

    $code = $LASTEXITCODE
    $rows = 0
    if (Test-Path $outCsv) {
        $rows = @(Import-Csv $outCsv -ErrorAction SilentlyContinue).Count
    }
    Write-Log "[$i/$total] DONE  $abbr  exit=$code  raw_rows=$rows"

    # Place ID dedupe + keep Pharmacy / Drug store
    if ((Test-Path $outCsv) -and $rows -gt 0) {
        python (Join-Path $root "postprocess_pharmacies.py") $outCsv -o $cleanCsv
        if (Test-Path $cleanCsv) {
            $cleanRows = @(Import-Csv $cleanCsv -ErrorAction SilentlyContinue).Count
            Write-Log "[$i/$total] CLEAN $abbr  pharmacy/drugstore rows=$cleanRows -> cleaned\pharmacies-$abbr-clean.csv"
        }
    }
}

Write-Log "=== ALL PENDING STATES FINISHED ==="
Write-Host ""
Write-Host "Raw CSVs:     $outDir" -ForegroundColor Green
Write-Host "Clean CSVs:   $cleanDir" -ForegroundColor Green
Write-Host "Log:          $log" -ForegroundColor Green
Write-Host ""
Write-Host "AL/AR/AZ already done. If AK/CO/CT/DE look thin, run:" -ForegroundColor Yellow
Write-Host "  .\scrape_force_states.ps1 -States AK,CO,CT,DE" -ForegroundColor Yellow
Write-Host "Dense metros use ZIP overlays (like AZ). Rebuild with:" -ForegroundColor Yellow
Write-Host "  python build_zip_overlays.py" -ForegroundColor Yellow
Write-Host "  python generate_usa_pharmacy_queries.py --keep-existing" -ForegroundColor Yellow
