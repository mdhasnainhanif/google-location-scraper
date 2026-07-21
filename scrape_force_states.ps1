# scrape_force_states.ps1
# Force re-scrape states with ZIP + dual-term queries (AR/AL/AZ-scale coverage).
# Run in YOUR local PowerShell. Safe to run while FL finishes, or after.
#
# Example:
#   .\scrape_force_states.ps1
#   .\scrape_force_states.ps1 -States AK,CO,CT,DE
#   .\scrape_force_states.ps1 -States CA -Depth 20

param(
    # PowerShell: -States AK,CO,CT,DE  OR  -States "AK,CO,CT,DE"
    [string[]]$States = @("AK", "CO", "CT", "DE"),
    [int]$Depth = 20,
    [int]$Concurrency = 2,
    [string]$Inactivity = "15m"
)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$outDir = Join-Path $root "gmaps-output"
$cleanDir = Join-Path $outDir "cleaned"
$incomplete = Join-Path $outDir "incomplete"
$log = Join-Path $outDir "scrape-force-states.log"
New-Item -ItemType Directory -Force -Path $outDir, $cleanDir, $incomplete | Out-Null

function Write-Log([string]$msg) {
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $msg"
    Write-Host $line
    Add-Content -Path $log -Value $line
}

# Flatten: array args and/or comma-separated strings
$list = @(
    $States |
        ForEach-Object { $_ -split "[,\s]+" } |
        ForEach-Object { $_.Trim().ToUpper() } |
        Where-Object { $_ -match "^[A-Z]{2}$" }
)
Write-Log "=== Force ZIP re-scrape started ==="
Write-Log "States: $($list -join ', ')  depth=$Depth"

docker info 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: Docker is not running. Start Docker Desktop first." -ForegroundColor Red
    exit 1
}

$i = 0
foreach ($abbr in $list) {
    $i++
    $candidates = @(
        Get-ChildItem (Join-Path $root "usa_pharmacy_queries_by_state\$abbr`_*.txt") -ErrorAction SilentlyContinue
        Get-ChildItem (Join-Path $root "usa_pharmacy_queries_done\$abbr`_*.txt") -ErrorAction SilentlyContinue
    )
    $queryFile = $candidates | Select-Object -First 1
    if (-not $queryFile) {
        Write-Log "[$i/$($list.Count)] ERROR $abbr - no query file (run build_zip_overlays + generate first)"
        continue
    }

    $outCsv = Join-Path $outDir "pharmacies-$abbr.csv"
    $cleanCsv = Join-Path $cleanDir "pharmacies-$abbr-clean.csv"
    $qCount = @(Get-Content $queryFile.FullName | Where-Object { $_.Trim() -ne "" }).Count

    # Backup thin/old CSV before overwrite
    if (Test-Path $outCsv) {
        $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $bak = Join-Path $incomplete "pharmacies-$abbr-before-zip-$stamp.csv"
        Move-Item $outCsv $bak -Force
        Write-Log "[$i/$($list.Count)] backed up old CSV -> incomplete\$(Split-Path $bak -Leaf)"
    }

    # Stop leftover container for this state if any
    docker rm -f "gmaps-$abbr" 2>$null | Out-Null

    Write-Log "[$i/$($list.Count)] START $abbr  queries=$qCount  -> pharmacies-$abbr.csv"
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
    if (Test-Path $outCsv) {
        $rows = @(Import-Csv $outCsv -ErrorAction SilentlyContinue).Count
    }
    Write-Log "[$i/$($list.Count)] DONE  $abbr  exit=$code  raw_rows=$rows"

    if ((Test-Path $outCsv) -and $rows -gt 0) {
        python (Join-Path $root "postprocess_pharmacies.py") $outCsv -o $cleanCsv
        if (Test-Path $cleanCsv) {
            $cleanRows = @(Import-Csv $cleanCsv -ErrorAction SilentlyContinue).Count
            Write-Log "[$i/$($list.Count)] CLEAN $abbr  pharmacy/drugstore rows=$cleanRows"
        }
    }
}

Write-Log "=== FORCE RE-SCRAPE FINISHED ==="
Write-Host ""
Write-Host "Raw:    $outDir" -ForegroundColor Green
Write-Host "Clean:  $cleanDir" -ForegroundColor Green
Write-Host "Log:    $log" -ForegroundColor Green
