# Overnight Unattended Pipeline

## Goal

Run Google Maps scrapes overnight without Cursor: one Docker container per state, checkpointed in SQLite.

## Configure datasets

Edit `$datasets` in `overnight_pipeline.ps1`:

```powershell
$datasets = @(
    @{ Name = "my_dataset"; Prefix = "my_dataset"; QueryDir = "queries\my_dataset"; OutSub = "my_dataset" }
)
```

- **Name** — ID in `gmaps-output/datasets.db`
- **Prefix** — raw CSV name: `{Prefix}-{ST}.csv`
- **QueryDir** — folder with `{ST}_*.txt` query lists (one query per line)
- **OutSub** — subfolder under `gmaps-output/` (use `""` for root)

If `$datasets` is empty, the script exits after DB init.

## Outputs

| What | Where |
|------|--------|
| CSV | `gmaps-output/` (+ optional subfolders) |
| SQLite DB | `gmaps-output/datasets.db` (deduped by `place_id`) |
| Checkpoint | `gmaps-output/pipeline_checkpoint.json` |
| Log | `gmaps-output/overnight_pipeline.log` |

## Start (local terminal)

1. **Docker Desktop** running
2. Laptop awake while plugged in

```powershell
cd "C:\Users\USER\Desktop\hasnain\scraper\google-maps-scraper"
.\overnight_pipeline.ps1 -DeadlineHours 72 -Concurrency 4
```

Or double-click `RUN_OVERNIGHT.bat`.

## Post-process

```powershell
python postprocess_places.py --dataset my_dataset gmaps-output/my_dataset/my_dataset-TX.csv
```

Dedupe only (no category filters). Import clean CSVs with `python db_store.py import-csv ...`.
