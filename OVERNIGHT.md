# Overnight Unattended Pipeline

## Goal

Automatically complete, without Cursor:

1. **Pharmacies** (all 50 states — county + ZIP for dense metros)
2. **Police Stations** (every county, multi-keyword)
3. **Volunteer Coordination Centers** (every county, multi-keyword)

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
.\RUN_OVERNIGHT.bat
```

Leave that window open.

## Resume after crash / reboot

Same command. States with `status=ok` in the DB are skipped.

## Check progress

```powershell
python db_store.py status
Get-Content gmaps-output\overnight_pipeline.log -Tail 40
```

## Realistic timing

Full USA × 3 datasets is **very large**. Overnight will push pharmacies as far as possible, then police, then volunteer.
If not finished by morning, re-run `.\RUN_OVERNIGHT.bat` — it resumes from checkpoint.

## Notes

- Pharmacies **AL / AR / AZ** = already good (not redone)
- Pharmacies **AK / CO / CT / DE / CA / FL** = ZIP force-redo until DB says `ok`
- Max **3 attempts** per state, then continues
- Duplicates skipped via Place ID in CSV clean + SQLite `UNIQUE(dataset, place_id)`
