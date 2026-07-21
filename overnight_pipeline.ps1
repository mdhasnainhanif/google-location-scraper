# overnight_pipeline.ps1
# Unattended overnight runner: Pharmacies -> Police Stations -> Volunteer Centers
# Checkpointed in SQLite (gmaps-output/datasets.db) + pipeline_checkpoint.json
#
# Run in YOUR Windows PowerShell / double-click RUN_OVERNIGHT.bat
# Does NOT need Cursor. Safe to re-run (skips completed states).

param(
    [int]$Depth = 20,
    [int]$Concurrency = 4,
    [string]$Inactivity = "12m",
    [int]$MaxAttempts = 3,
    [int]$DeadlineHours = 18,
    # Pharmacies already known-good (ZIP/county complete) — do not force redo
    [string[]]$PharmacySkipGood = @("AL", "AR", "AZ"),
    # Pharmacies that MUST use ZIP force path even if a thin CSV exists
    [string[]]$PharmacyForceRedo = @("AK", "CO", "CT", "DE", "CA", "FL")
)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$outRoot = Join-Path $root "gmaps-output"
$log = Join-Path $outRoot "overnight_pipeline.log"
$db = Join-Path $outRoot "datasets.db"
$image = "google-maps-scraper:local"
$deadline = (Get-Date).AddHours($DeadlineHours)

$datasets = @(
    @{ Name = "pharmacies";         Prefix = "pharmacies"; QueryDir = "queries\pharmacies";         OutSub = "" },
    @{ Name = "police_stations";    Prefix = "police";     QueryDir = "queries\police_stations";    OutSub = "police_stations" },
    @{ Name = "volunteer_centers";  Prefix = "volunteer";  QueryDir = "queries\volunteer_centers";  OutSub = "volunteer_centers" }
)

$allStates = @(
    "AL","AK","AZ","AR","CA","CO","CT","DE","FL","GA","HI","ID","IL","IN","IA","KS",
    "KY","LA","ME","MD","MA","MI","MN","MS","MO","MT","NE","NV","NH","NJ","NM","NY",
    "NC","ND","OH","OK","OR","PA","RI","SC","SD","TN","TX","UT","VT","VA","WA","WV","WI","WY"
)

New-Item -ItemType Directory -Force -Path $outRoot | Out-Null

function Write-Log([string]$msg) {
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $msg"
    Write-Host $line
    Add-Content -Path $log -Value $line
}

function Ensure-Docker {
    docker info 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Log "ERROR: Docker is not running. Start Docker Desktop."
        exit 1
    }
}

function Get-BusyStates {
    $names = @(docker ps --format "{{.Names}}" 2>$null)
    $busy = @{}
    foreach ($n in $names) {
        if ($n -match '^gmaps-([a-z]+)-([A-Z]{2})$') {
            $busy[$Matches[2]] = $true
        } elseif ($n -match '^gmaps-([A-Z]{2})$') {
            $busy[$Matches[1]] = $true
        }
    }
    return $busy
}

function Get-ProgressStatus([string]$dataset, [string]$state) {
    $row = python -c @"
import sqlite3,sys
c=sqlite3.connect(r'$db')
r=c.execute('SELECT status,raw_rows,clean_rows,attempts FROM scrape_progress WHERE dataset=? AND state_abbr=?',('$dataset','$state')).fetchone()
print('|'.join(str(x) for x in r) if r else 'missing|0|0|0')
"@
    return $row.Trim()
}

function Set-Progress([string]$dataset, [string]$state, [string]$status, [int]$raw = 0, [int]$clean = 0, [string]$err = "") {
    $pyArgs = @("db_store.py", "--db", $db, "set-progress", "--dataset", $dataset, "--state", $state, "--status", $status, "--raw", "$raw", "--clean", "$clean")
    if ($err) { $pyArgs += @("--error", $err) }
    & python @pyArgs | Out-Null
}

function Import-Clean([string]$dataset, [string]$state, [string]$cleanCsv) {
    if (-not (Test-Path $cleanCsv)) { return 0 }
    & python db_store.py --db $db import-csv --dataset $dataset --state $state $cleanCsv | Out-Null
    return 1
}

function Find-QueryFile([string]$queryDir, [string]$state) {
    $p = Join-Path $root $queryDir
    $f = Get-ChildItem (Join-Path $p "$state`_*.txt") -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -notmatch '_counties' } |
        Select-Object -First 1
    return $f
}

function Resolve-Paths([hashtable]$ds, [string]$state) {
    $outDir = if ($ds.OutSub) { Join-Path $outRoot $ds.OutSub } else { $outRoot }
    $cleanDir = Join-Path $outDir "cleaned"
    New-Item -ItemType Directory -Force -Path $outDir, $cleanDir | Out-Null
    $raw = Join-Path $outDir "$($ds.Prefix)-$state.csv"
    $clean = Join-Path $cleanDir "$($ds.Prefix)-$state-clean.csv"
    # Legacy pharmacy path also checked
    if ($ds.Name -eq "pharmacies") {
        $legacy = Join-Path $outRoot "pharmacies-$state.csv"
        if ((Test-Path $legacy) -and -not (Test-Path $raw)) { $raw = $legacy }
        $legacyClean = Join-Path $outRoot "cleaned\pharmacies-$state-clean.csv"
        if ((Test-Path $legacyClean) -and -not (Test-Path $clean)) { $clean = $legacyClean }
        # Special historical filenames
        if ($state -eq "AR") {
            $ar = Join-Path $outRoot "pharmacies-arkansas-all-counties.csv"
            if ((Test-Path $ar) -and ((Csv-RowCount $raw) -eq 0)) { $raw = $ar }
        }
        if ($state -eq "AL") {
            $alCandidates = @(
                Get-ChildItem (Join-Path $root "gmapsdata\*.csv") -ErrorAction SilentlyContinue
            )
            # Prefer largest AL-related csv in gmapsdata if no pharmacies-AL.csv
            if ((Csv-RowCount $raw) -eq 0 -and $alCandidates) {
                $best = $alCandidates | Sort-Object Length -Descending | Select-Object -First 1
                if ($best) { $raw = $best.FullName }
            }
        }
    }
    return @{ OutDir = $outDir; CleanDir = $cleanDir; Raw = $raw; Clean = $clean }
}

function Csv-RowCount([string]$path) {
    if (-not (Test-Path $path)) { return 0 }
    try { return @(Import-Csv $path -ErrorAction SilentlyContinue).Count } catch { return 0 }
}

function Should-SkipPharmacy([string]$state, [string]$rawPath, [string]$cleanPath) {
    $rawN = Csv-RowCount $rawPath
    $cleanN = Csv-RowCount $cleanPath
    if ($PharmacySkipGood -contains $state) {
        if ($rawN -gt 0 -or $cleanN -gt 0) { return $true }
    }
    # Force-redo list: skip only if already marked ok in DB after ZIP redo
    $prog = Get-ProgressStatus "pharmacies" $state
    $status = ($prog -split '\|')[0]
    if ($status -eq "ok" -and $cleanN -gt 0) { return $true }
    if (($PharmacyForceRedo -contains $state) -and ($status -ne "ok")) {
        return $false
    }
    # Other states: skip if we already have a successful clean file from this pipeline
    if ($status -eq "ok" -and $cleanN -gt 0) { return $true }
    # Skip if raw exists from pending scrape and not in force list and status ok-ish
    if ($status -eq "ok") { return $true }
    return $false
}

function Invoke-StateScrape([hashtable]$ds, [string]$state) {
    $paths = Resolve-Paths $ds $state
    $qfile = Find-QueryFile $ds.QueryDir $state
    if (-not $qfile) {
        Write-Log "ERROR $($ds.Name)/$state missing query file"
        Set-Progress $ds.Name $state "failed" 0 0 "missing query file"
        return $false
    }

    # Pharmacy force-redo: backup thin CSV
    if ($ds.Name -eq "pharmacies" -and ($PharmacyForceRedo -contains $state)) {
        $prog = Get-ProgressStatus "pharmacies" $state
        $st = ($prog -split '\|')[0]
        if ($st -ne "ok" -and (Test-Path $paths.Raw)) {
            $inc = Join-Path $outRoot "incomplete"
            New-Item -ItemType Directory -Force -Path $inc | Out-Null
            $bak = Join-Path $inc ("pharmacies-{0}-before-overnight-{1}.csv" -f $state, (Get-Date -Format "yyyyMMdd-HHmmss"))
            Move-Item $paths.Raw $bak -Force -ErrorAction SilentlyContinue
            Write-Log "Backed up thin $($paths.Raw) -> $bak"
        }
    }

    $container = "gmaps-$($ds.Name.Substring(0,[Math]::Min(6,$ds.Name.Length)))-$state"
    # shorter stable names
    $container = switch ($ds.Name) {
        "pharmacies" { "gmaps-pharm-$state" }
        "police_stations" { "gmaps-police-$state" }
        "volunteer_centers" { "gmaps-vol-$state" }
        default { "gmaps-$state" }
    }

    docker rm -f $container 2>$null | Out-Null
    Set-Progress $ds.Name $state "running" 0 0

    $qCount = @(Get-Content $qfile.FullName | Where-Object { $_.Trim() -ne "" }).Count
    Write-Log "START $($ds.Name)/$state queries=$qCount -> $($paths.Raw)"

    docker run --rm --name $container `
        -v "$($qfile.FullName):/queries.txt:ro" `
        -v "$($paths.OutDir):/out" `
        $image `
        -input /queries.txt `
        -results "/out/$($ds.Prefix)-$state.csv" `
        -depth $Depth `
        -c $Concurrency `
        -exit-on-inactivity $Inactivity

    $code = $LASTEXITCODE
    # Resolve actual raw path after write
    $rawPath = Join-Path $paths.OutDir "$($ds.Prefix)-$state.csv"
    $rawN = Csv-RowCount $rawPath
    if ($rawN -eq 0) {
        Set-Progress $ds.Name $state "failed" 0 0 "exit=$code raw_rows=0"
        Write-Log "FAIL $($ds.Name)/$state exit=$code raw=0"
        return $false
    }

    $cleanPath = Join-Path $paths.CleanDir "$($ds.Prefix)-$state-clean.csv"
    & python postprocess_places.py --dataset $ds.Name $rawPath -o $cleanPath
    $cleanN = Csv-RowCount $cleanPath
    Import-Clean $ds.Name $state $cleanPath | Out-Null
    Set-Progress $ds.Name $state "ok" $rawN $cleanN
    Write-Log "DONE $($ds.Name)/$state raw=$rawN clean=$cleanN -> DB"
    return $true
}

function Seed-ExistingPharmacyProgress {
    Write-Log "Seeding pharmacy progress from existing CSVs..."
    # Minimum raw rows to treat a force-redo state as already good enough
    $minForce = @{
        "AK" = 200; "CO" = 1500; "CT" = 900; "DE" = 200;
        "CA" = 2000; "FL" = 2000; "GA" = 1500
    }

    foreach ($st in $allStates) {
        $paths = Resolve-Paths $datasets[0] $st
        $rawN = Csv-RowCount $paths.Raw
        $cleanN = Csv-RowCount $paths.Clean
        $prog = Get-ProgressStatus "pharmacies" $st
        $status = ($prog -split '\|')[0]
        if ($status -eq "ok") { continue }

        if ($cleanN -eq 0 -and $rawN -gt 0) {
            & python postprocess_places.py --dataset pharmacies $paths.Raw -o $paths.Clean 2>$null
            $cleanN = Csv-RowCount $paths.Clean
        }

        $markOk = $false
        if ($PharmacySkipGood -contains $st -and ($rawN -gt 0 -or $cleanN -gt 0)) {
            $markOk = $true
        } elseif ($PharmacyForceRedo -contains $st) {
            $need = 999999
            if ($minForce.ContainsKey($st)) { $need = [int]$minForce[$st] }
            if ($rawN -ge $need -and $cleanN -gt 0) { $markOk = $true }
        } elseif ($cleanN -gt 0) {
            $markOk = $true
        }

        if ($markOk -and $cleanN -gt 0) {
            Import-Clean "pharmacies" $st $paths.Clean | Out-Null
            Set-Progress "pharmacies" $st "ok" $rawN $cleanN
            Write-Log "SEED OK pharmacies/$st raw=$rawN clean=$cleanN"
        }
    }
}

function Wait-ForExistingScrapers {
    # Do NOT block all night. Kill stalled containers, wait briefly, then proceed.
    $maxWaitMin = 8
    $stallMin = 15
    $started = Get-Date
    Write-Log "Smart wait: max ${maxWaitMin}m; kill scrapers with no CSV growth for ${stallMin}m"

    while (((Get-Date) - $started).TotalMinutes -lt $maxWaitMin) {
        $busy = @(docker ps --format "{{.Names}}" 2>$null | Where-Object {
            $_ -like "gmaps-*" -and $_ -ne "gmaps-web"
        })
        if ($busy.Count -eq 0) {
            Write-Log "No conflicting scrapers running."
            return
        }

        foreach ($name in $busy) {
            $st = $null
            if ($name -match 'gmaps-(?:pharm|police|vol)-([A-Z]{2})$') { $st = $Matches[1] }
            elseif ($name -match 'gmaps-([A-Z]{2})$') { $st = $Matches[1] }
            if (-not $st) { continue }

            $csv = Join-Path $outRoot "pharmacies-$st.csv"
            if (-not (Test-Path $csv)) { continue }
            $ageMin = ((Get-Date) - (Get-Item $csv).LastWriteTime).TotalMinutes
            if ($ageMin -ge $stallMin) {
                Write-Log "KILL stalled $name (CSV idle ${ageMin:N0}m) -> $csv"
                docker rm -f $name 2>$null | Out-Null
            }
        }

        $busy2 = @(docker ps --format "{{.Names}}" 2>$null | Where-Object {
            $_ -like "gmaps-*" -and $_ -ne "gmaps-web"
        })
        if ($busy2.Count -eq 0) {
            Write-Log "No conflicting scrapers running."
            return
        }
        Write-Log ("Waiting briefly on: " + ($busy2 -join ", "))
        Start-Sleep -Seconds 60
    }

    # After max wait: kill leftovers so pipeline is never blocked overnight again
    $left = @(docker ps --format "{{.Names}}" 2>$null | Where-Object {
        $_ -like "gmaps-*" -and $_ -ne "gmaps-web"
    })
    foreach ($name in $left) {
        Write-Log "KILL leftover after max wait: $name"
        docker rm -f $name 2>$null | Out-Null
    }
    Write-Log "Proceeding with overnight pipeline now."
}

# -------------------- MAIN --------------------
Write-Log "=== OVERNIGHT PIPELINE START ==="
Write-Log "Deadline: $deadline  depth=$Depth  image=$image"
Ensure-Docker
Wait-ForExistingScrapers

Write-Log "Init DB + generate query files for all datasets..."
python db_store.py --db $db init
python build_zip_overlays.py 2>$null | Out-Null
python generate_dataset_queries.py --all --keep-existing
if ($LASTEXITCODE -ne 0) {
    Write-Log "ERROR generating queries"
    exit 1
}

# Also keep legacy pharmacy query folder in sync for compatibility
if (Test-Path (Join-Path $root "usa_pharmacy_queries_by_state")) {
    Write-Log "Refreshing legacy pharmacy queries (keep-existing)..."
    python generate_usa_pharmacy_queries.py --keep-existing 2>$null | Out-Null
}

Seed-ExistingPharmacyProgress

foreach ($ds in $datasets) {
    Write-Log "======== DATASET $($ds.Name) ========"
    $pass = 0
    while ((Get-Date) -lt $deadline) {
        $pass++
        $busy = Get-BusyStates
        $pending = @()
        foreach ($st in $allStates) {
            $prog = Get-ProgressStatus $ds.Name $st
            $parts = $prog -split '\|'
            $status = $parts[0]
            $attempts = [int]$parts[3]

            if ($status -eq "ok") { continue }

            if ($ds.Name -eq "pharmacies") {
                $paths = Resolve-Paths $ds $st
                if (Should-SkipPharmacy $st $paths.Raw $paths.Clean) {
                    $cn = Csv-RowCount $paths.Clean
                    $rn = Csv-RowCount $paths.Raw
                    if ($cn -gt 0) {
                        Import-Clean "pharmacies" $st $paths.Clean | Out-Null
                        Set-Progress "pharmacies" $st "ok" $rn $cn
                    }
                    continue
                }
            }

            if ($attempts -ge $MaxAttempts -and $status -eq "failed") {
                Write-Log "GIVE UP $($ds.Name)/$st after $attempts attempts"
                continue
            }

            if ($busy.ContainsKey($st)) {
                Write-Log "WAIT $($ds.Name)/$st (container busy)"
                continue
            }

            $pending += $st
        }

        if ($pending.Count -eq 0) {
            # Check if any still failed under max attempts
            $left = 0
            foreach ($st in $allStates) {
                $prog = Get-ProgressStatus $ds.Name $st
                $parts = $prog -split '\|'
                if ($parts[0] -ne "ok" -and [int]$parts[3] -lt $MaxAttempts) {
                    if ((Get-BusyStates).ContainsKey($st)) { $left++ ; continue }
                    # if not busy and not ok, still pending somehow
                    if ($parts[0] -ne "ok") { $left++ }
                }
            }
            # Recompute strictly
            $still = @()
            $busy2 = Get-BusyStates
            foreach ($st in $allStates) {
                $prog = Get-ProgressStatus $ds.Name $st
                $parts = $prog -split '\|'
                if ($parts[0] -eq "ok") { continue }
                if ([int]$parts[3] -ge $MaxAttempts) { continue }
                if ($busy2.ContainsKey($st)) { $still += $st; continue }
                $still += $st
            }
            if ($still.Count -eq 0) {
                Write-Log "DATASET COMPLETE: $($ds.Name)"
                break
            }
            Write-Log "Pass ${pass}: waiting on $($still.Count) units (busy or retry)..."
            Start-Sleep -Seconds 90
            continue
        }

        Write-Log "Pass ${pass}: $($pending.Count) states queued for $($ds.Name)"
        foreach ($st in $pending) {
            if ((Get-Date) -ge $deadline) {
                Write-Log "Deadline reached during $($ds.Name)"
                break
            }
            $busyNow = Get-BusyStates
            if ($busyNow.ContainsKey($st)) {
                Write-Log "SKIP busy $st"
                continue
            }
            try {
                Invoke-StateScrape $ds $st | Out-Null
            } catch {
                Write-Log "EXCEPTION $($ds.Name)/$st : $($_.Exception.Message)"
                Set-Progress $ds.Name $st "failed" 0 0 $_.Exception.Message
            }
        }
    }

    python db_store.py --db $db status
}

Write-Log "=== OVERNIGHT PIPELINE FINISHED ==="
python db_store.py --db $db status
python db_store.py --db $db checkpoint
Write-Host ""
Write-Host "Database: $db" -ForegroundColor Green
Write-Host "Checkpoint: $(Join-Path $outRoot 'pipeline_checkpoint.json')" -ForegroundColor Green
Write-Host "Log: $log" -ForegroundColor Green
Write-Host "CSV outputs under: $outRoot" -ForegroundColor Green
