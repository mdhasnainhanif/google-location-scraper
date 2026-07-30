# Overnight Unattended Pipeline

## Goal

Automatically complete, without Cursor:

1. **Pharmacies** (all 50 states — county + ZIP for dense metros)
2. **Police Stations** (county + city multi-phrase searches, Place ID merge)
3. **Volunteer Centers** (7 phrases per county, Place ID merge)

Results:

| What | Where |
|------|--------|
| CSV | `gmaps-output/` (+ `police_stations/`, `volunteer_centers/`) |
| SQLite DB | `gmaps-output/datasets.db` (deduped by `place_id`) |
| Checkpoint | `gmaps-output/pipeline_checkpoint.json` |
| Log | `gmaps-output/overnight_pipeline.log` |

## Start (your terminal — not Cursor)

1. Keep **Docker Desktop** running
2. Keep laptop awake (Power Options → Sleep = Never while plugged in)
3. Let any current scrapers finish **or** just start the overnight script — it **waits** for `gmaps-*` containers, then continues

```powershell
cd "C:\Users\wajiz.pk\OneDrive\Desktop\hasnain\scraper\google-maps-scraper"
.\overnight_pipeline.ps1 -DeadlineHours 72 -Concurrency 4
```

Or: `.\RUN_OVERNIGHT.bat`

Leave that window open.

### Expanded police / volunteer coverage (v2)

First run after this update resets police + volunteer progress once (marker: `gmaps-output/.coverage_schema_v2`) and regenerates multi-phrase query files. Pharmacies stay completed.

To force another full police/volunteer redo:

```powershell
Remove-Item gmaps-output\.coverage_schema_v2 -ErrorAction SilentlyContinue
.\overnight_pipeline.ps1 -DeadlineHours 72 -Concurrency 4 -ExpandCoverage $true
```

## Resume after crash / reboot

Same command. States with `status=ok` in the DB are skipped. Ctrl+C saves checkpoint then stops after the current state.

## Live terminal (always looks “running”)

Overnight prints a live status board (state / query / fetched / overall counts).  
Also:

```powershell
.\RUN_WATCH.bat
```

Ctrl+C on the watcher only stops watching, not overnight.

## Check progress

```powershell
python db_store.py status
python db_store.py final-summary
Get-Content gmaps-output\overnight_pipeline.log -Tail 40
```

## Notes

- Pharmacies **AL / AR / AZ** = already good (not redone)
- Police queries: Station / Department / near + Sheriff; county + city/county from ZIP geo
- Volunteer: 7 phrases per county
- Dedup: Place ID in postprocess + SQLite `UNIQUE(dataset, place_id)`
- Retries: docker start + empty CSV retries with backoff; max 3 state attempts then continue
- Watchdog kills zombie containers after scrapemate exits
