# overnight_pipeline.ps1
# Unattended overnight runner: Pharmacies -> Police Stations -> Volunteer Centers
# Checkpointed in SQLite (gmaps-output/datasets.db) + pipeline_checkpoint.json
#
# Run in YOUR Windows PowerShell / double-click RUN_OVERNIGHT.bat
# Does NOT need Cursor. Safe to re-run (skips completed states).

param(
    # Depth 10 is much faster than 20 (fewer place-detail jobs) while ZIP overlays keep coverage
    [int]$Depth = 10,
    [int]$Concurrency = 4,
    [string]$Inactivity = "5m",
    [int]$MaxAttempts = 3,
    [int]$DeadlineHours = 18,
    # One-time: regenerate expanded police/volunteer queries + reset those datasets to pending
    [bool]$ExpandCoverage = $true,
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
$pipelineStartedAt = (Get-Date).ToUniversalTime().ToString("o")
$script:StopRequested = $false
$script:FailedUnits = New-Object System.Collections.Generic.List[string]

# Graceful Ctrl+C: finish saving current unit, then exit (do not kill mid-write silently)
try {
    [Console]::TreatControlCAsInput = $false
} catch {}
$null = Register-ObjectEvent -InputObject ([System.Console]) -EventName CancelKeyPress -Action {
    $Event.SourceEventArgs.Cancel = $true
    $global:StopRequested = $true
    Write-Host "`nCtrl+C received - will stop after current state saves progress..." -ForegroundColor Yellow
} -ErrorAction SilentlyContinue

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

function Show-LiveBoard([string]$dataset, [string]$state, [string]$container, [string]$rawPath) {
    $tail = ""
    if ($container) {
        $tail = (docker logs --tail 40 $container 2>$null | Out-String)
        if ($tail.Length -gt 8000) { $tail = $tail.Substring($tail.Length - 8000) }
    }
    & python overnight_live_status.py `
        --db $db `
        --dataset $dataset `
        --state $state `
        --container $container `
        --raw $rawPath `
        --started-at $pipelineStartedAt `
        --log-tail $tail 2>$null | Out-Host
}

function Invoke-StateScrape([hashtable]$ds, [string]$state) {
    $paths = Resolve-Paths $ds $state
    $qfile = Find-QueryFile $ds.QueryDir $state
    if (-not $qfile) {
        Write-Log "ERROR $($ds.Name)/$state missing query file"
        Set-Progress $ds.Name $state "failed" 0 0 "missing query file"
        $script:FailedUnits.Add("$($ds.Name)/$state") | Out-Null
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

    $container = switch ($ds.Name) {
        "pharmacies" { "gmaps-pharm-$state" }
        "police_stations" { "gmaps-police-$state" }
        "volunteer_centers" { "gmaps-vol-$state" }
        default { "gmaps-$state" }
    }

    docker rm -f $container 2>$null | Out-Null
    Set-Progress $ds.Name $state "running" 0 0
    python db_store.py --db $db checkpoint 2>$null | Out-Null

    $qCount = @(Get-Content $qfile.FullName | Where-Object { $_.Trim() -ne "" }).Count
    Write-Log "START $($ds.Name)/$state queries=$qCount -> $($paths.Raw)"
    Show-LiveBoard $ds.Name $state $container $paths.Raw

    # Detached run + hang watchdog: scrapemate often exits but Chromium keeps the
    # container alive forever, blocking the whole overnight pipeline (seen on KY/LA).
    $rawPathExpected = Join-Path $paths.OutDir "$($ds.Prefix)-$state.csv"
    $runOk = $false
    $dockerAttempts = 3
    for ($attempt = 1; $attempt -le $dockerAttempts; $attempt++) {
        if ($script:StopRequested -or $global:StopRequested) {
            Write-Log "Stop requested before docker run $($ds.Name)/$state"
            Set-Progress $ds.Name $state "pending" 0 0 "stop requested"
            return $false
        }

        docker rm -f $container 2>$null | Out-Null
        if ($attempt -gt 1) {
            $backoff = [Math]::Min(300, [int][Math]::Pow(2, $attempt) * 5)
            Write-Log "RETRY docker start $($ds.Name)/$state attempt=$attempt/$dockerAttempts backoff=${backoff}s"
            Start-Sleep -Seconds $backoff
        }

        docker run -d --name $container `
            -v "$($qfile.FullName):/queries.txt:ro" `
            -v "$($paths.OutDir):/out" `
            $image `
            -input /queries.txt `
            -results "/out/$($ds.Prefix)-$state.csv" `
            -depth $Depth `
            -c $Concurrency `
            -exit-on-inactivity $Inactivity 2>$null | Out-Null

        if ($LASTEXITCODE -ne 0) {
            Write-Log "docker run failed for $container (exit=$LASTEXITCODE) - will retry"
            continue
        }

        # Fast path: once scrapemate has exited, Chromium often keeps the container
        # zombie — kill after short CSV idle. Otherwise fall back to 15m idle.
        $stallKillMin = 15
        $stallAfterExitMin = 2
        $lastSize = -1
        $idleSince = Get-Date
        $scrapeExited = $false
        $boardEvery = 0
        while ($true) {
            if ($script:StopRequested -or $global:StopRequested) {
                Write-Log "Stop requested - saving partial $($ds.Name)/$state"
                docker rm -f $container 2>$null | Out-Null
                break
            }
            $running = @(docker ps -q -f "name=^/${container}$" 2>$null)
            if (-not $running -or $running.Count -eq 0) {
                $names = @(docker ps --format "{{.Names}}" 2>$null)
                if ($names -notcontains $container) { break }
            }
            if (-not $scrapeExited) {
                $tail = docker logs --tail 20 $container 2>$null | Out-String
                if ($tail -match 'scrapemate exited') { $scrapeExited = $true }
                if ($tail -match 'rate.?limit|429|Too Many Requests|unusual traffic') {
                    Write-Log "Possible rate limit on $container - waiting 120s then continuing"
                    Start-Sleep -Seconds 120
                }
            }
            if (Test-Path $rawPathExpected) {
                $sz = (Get-Item $rawPathExpected).Length
                if ($sz -ne $lastSize) {
                    $lastSize = $sz
                    $idleSince = Get-Date
                } else {
                    $idleMin = ((Get-Date) - $idleSince).TotalMinutes
                    $limit = if ($scrapeExited) { $stallAfterExitMin } else { $stallKillMin }
                    if ($idleMin -ge $limit) {
                        $why = if ($scrapeExited) { "scrapemate exited + CSV idle ${stallAfterExitMin}m" } else { "CSV idle ${stallKillMin}m" }
                        Write-Log "WATCHDOG kill $container ($why)"
                        docker rm -f $container 2>$null | Out-Null
                        break
                    }
                }
            } elseif ($scrapeExited -and (((Get-Date) - $idleSince).TotalMinutes -ge $stallAfterExitMin)) {
                Write-Log "WATCHDOG kill $container (scrapemate exited, no CSV growth)"
                docker rm -f $container 2>$null | Out-Null
                break
            }
            $boardEvery++
            if ($boardEvery % 2 -eq 0) {
                Show-LiveBoard $ds.Name $state $container $rawPathExpected
            }
            Start-Sleep -Seconds 30
        }
        docker rm -f $container 2>$null | Out-Null
        docker container prune -f 2>$null | Out-Null

        $rawN = Csv-RowCount $rawPathExpected
        if ($rawN -gt 0) {
            $runOk = $true
            break
        }
        Write-Log "FAIL empty CSV $($ds.Name)/$state docker-attempt=$attempt - retrying state scrape"
    }

    $rawPath = Join-Path $paths.OutDir "$($ds.Prefix)-$state.csv"
    $rawN = Csv-RowCount $rawPath
    if (-not $runOk -or $rawN -eq 0) {
        Set-Progress $ds.Name $state "failed" 0 0 "raw_rows=0 after retries"
        Write-Log "FAIL $($ds.Name)/$state raw=0 (continuing to next state)"
        $script:FailedUnits.Add("$($ds.Name)/$state") | Out-Null
        python db_store.py --db $db checkpoint 2>$null | Out-Null
        return $false
    }

    $cleanPath = Join-Path $paths.CleanDir "$($ds.Prefix)-$state-clean.csv"
    & python postprocess_places.py --dataset $ds.Name $rawPath -o $cleanPath
    $cleanN = Csv-RowCount $cleanPath
    Import-Clean $ds.Name $state $cleanPath | Out-Null
    Set-Progress $ds.Name $state "ok" $rawN $cleanN
    python db_store.py --db $db checkpoint 2>$null | Out-Null
    Write-Log "DONE $($ds.Name)/$state raw=$rawN clean=$cleanN duplicates_removed=$([Math]::Max(0,$rawN-$cleanN)) -> DB"
    Show-LiveBoard $ds.Name $state "" $rawPath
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
# Pharmacies: keep-existing. Police/volunteer: rewrite expanded multi-phrase queries.
python generate_dataset_queries.py --dataset pharmacies --keep-existing
python generate_dataset_queries.py --dataset police_stations
python generate_dataset_queries.py --dataset volunteer_centers
if ($LASTEXITCODE -ne 0) {
    Write-Log "ERROR generating queries"
    exit 1
}

$schemaMarker = Join-Path $outRoot ".coverage_schema_v2"
if ($ExpandCoverage -and -not (Test-Path $schemaMarker)) {
    Write-Log "ExpandCoverage: reset police_stations + volunteer_centers for expanded queries"
    python db_store.py --db $db reset-dataset --dataset police_stations
    python db_store.py --db $db reset-dataset --dataset volunteer_centers
    Set-Content -Path $schemaMarker -Value "v2 expanded $(Get-Date -Format o)"
}

# Also keep legacy pharmacy query folder in sync for compatibility
if (Test-Path (Join-Path $root "usa_pharmacy_queries_by_state")) {
    Write-Log "Refreshing legacy pharmacy queries (keep-existing)..."
    python generate_usa_pharmacy_queries.py --keep-existing 2>$null | Out-Null
}

Seed-ExistingPharmacyProgress
Show-LiveBoard "" "" "" ""

foreach ($ds in $datasets) {
    if ($script:StopRequested -or $global:StopRequested) { break }
    Write-Log "======== DATASET $($ds.Name) ========"
    $pass = 0
    while ((Get-Date) -lt $deadline) {
        if ($script:StopRequested -or $global:StopRequested) {
            Write-Log "Stop requested - checkpoint and exit"
            python db_store.py --db $db checkpoint 2>$null | Out-Null
            break
        }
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
            if ($script:StopRequested -or $global:StopRequested) {
                Write-Log "Stop requested during $($ds.Name)"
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
                $script:FailedUnits.Add("$($ds.Name)/$st") | Out-Null
            }
        }
    }

    python db_store.py --db $db status
}

Write-Log "=== OVERNIGHT PIPELINE FINISHED ==="
python db_store.py --db $db checkpoint
python db_store.py --db $db final-summary --started-at $pipelineStartedAt
if ($script:FailedUnits.Count -gt 0) {
    Write-Log ("Failed units this run: " + ($script:FailedUnits -join ", "))
}
python db_store.py --db $db status
Write-Host ""
Write-Host "Database: $db" -ForegroundColor Green
Write-Host "Checkpoint: $(Join-Path $outRoot 'pipeline_checkpoint.json')" -ForegroundColor Green
Write-Host "Log: $log" -ForegroundColor Green
Write-Host "CSV outputs under: $outRoot" -ForegroundColor Green
Write-Log "Done. Re-run to resume any pending/failed units under MaxAttempts."
