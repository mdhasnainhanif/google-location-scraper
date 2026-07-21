# Developer Setup Guide

Guide for developers joining this fork of [gosom/google-maps-scraper](https://github.com/gosom/google-maps-scraper).

This repo adds a **USA pharmacies** pipeline on top of the upstream Google Maps scraper: generate county/ZIP queries, scrape with Docker, then clean and dedupe CSVs.

| You want… | Go here |
|-----------|---------|
| Set up and run pharmacy scrapes | This file |
| Upstream CLI / Web UI / REST API | [README.md](README.md) |
| Go coding conventions | [AGENTS.md](AGENTS.md) |
| SaaS / multi-user platform | [docs/saas.md](docs/saas.md) |

---

## Dependencies

### Runtime (required for pharmacy scrapes)

| Dependency | Version | Why |
|------------|---------|-----|
| **Docker Desktop** | Latest stable, running | Runs the scraper (Playwright + Chromium) |
| **Python** | 3.10+ | Query generation + CSV post-processing |
| **PowerShell** | 5.1+ (Windows) | Scrape orchestration scripts |
| **Disk space** | Several GB free | Docker image + CSV outputs |

Pharmacy Python scripts use the **standard library only** (`csv`, `pathlib`, `argparse`, …).  
There is **no** `requirements.txt` and **no** `pip install` step.

### Dev dependencies (only if you change Go code)

| Dependency | Version | Why |
|------------|---------|-----|
| **Go** | 1.26.5+ (see `go.mod`) | Build / test the scraper binary |
| **Make** | Optional | `make test`, `make lint`, `make format` |
| **golangci-lint** | Via Go tools (`go.mod` `tool` block) | `make lint` |
| **govulncheck** | Via Go tools | `make vuln` |
| **pre-commit** | Optional | Local hooks (build / lint / test) |

Install Go module tools:

```bash
go mod download
```

Lint / vuln tools are declared in `go.mod` under `tool (...)` and invoked through Make:

```bash
make lint
make vuln
make test
```

### Optional

| Tool | Purpose |
|------|---------|
| Git | Clone / version control |
| Cursor / VS Code | Editing (run long scrapes in a **local** terminal, not the IDE) |

---

## Important: use the local Docker image

Do **not** rely on the public Hub image (`gosom/google-maps-scraper`) for this fork.

This fork includes a Playwright / scrapemate fix. Always build and use:

```text
google-maps-scraper:local
```

```bash
docker build -t google-maps-scraper:local .
```

First build can take several minutes (downloads Chromium and system deps).

---

## Project layout (pharmacy workflow)

```text
google-maps-scraper/
├── generate_usa_pharmacy_queries.py   # Build per-state query files
├── build_zip_overlays.py              # Dense-metro ZIP query overlays
├── postprocess_pharmacies.py          # Filter + Place ID dedupe
├── scrape_pending_states.ps1          # Scrape all pending states
├── scrape_one_state.ps1               # Scrape one state
├── scrape_force_states.ps1            # Force re-scrape (backup old CSV)
├── RUN_SCRAPE_LOCAL.bat               # Windows double-click launcher
├── data/
│   ├── state_and_county_fips_master.csv
│   ├── zip_county_geo.csv
│   └── zip_overlays/                  # {ST}_zips.txt, exclude lists
├── usa_pharmacy_queries_by_state/     # PENDING query files
├── usa_pharmacy_queries_done/         # DONE (skipped by default)
├── usa_pharmacy_counts_by_state.csv
└── gmaps-output/
    ├── pharmacies-XX.csv              # Raw scrape
    ├── cleaned/pharmacies-XX-clean.csv
    └── incomplete/                    # Backups before force redo
```

---

## First-time setup

### 1. Clone the repo

```bash
git clone <your-fork-or-repo-url>
cd google-maps-scraper
```

### 2. Install runtime tools

- Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and start it
- Install [Python 3.10+](https://www.python.org/downloads/) (ensure `python` is on `PATH`)

Verify:

```bash
docker info
python --version
```

### 3. Build the local scraper image

```bash
docker build -t google-maps-scraper:local .
```

### 4. (Optional) Generate / refresh query files

If query folders are already present and up to date, you can skip this.

```bash
# Dense-county ZIP overlays (needs data/zip_county_geo.csv)
python build_zip_overlays.py

# Per-state pharmacy + drug store queries
python generate_usa_pharmacy_queries.py

# Safe regenerate while a scrape is already running
python generate_usa_pharmacy_queries.py --keep-existing

# Only specific states
python generate_usa_pharmacy_queries.py --only AK,CO,CT --keep-existing
```

Each location becomes two queries:

- `pharmacies in …`
- `drug store in …`

States listed in `SKIP_STATES` inside `generate_usa_pharmacy_queries.py` are written to `usa_pharmacy_queries_done/` (skipped by the pending scraper).

### 5. (Optional) Web UI

```bash
docker run -d --name gmaps-web -p 8080:8080 \
  -v "${PWD}/gmapsdata:/gmapsdata" \
  google-maps-scraper:local \
  -data-folder /gmapsdata
```

Open http://localhost:8080

---

## Run scrapes

Prefer a **local PowerShell / Terminal** window for long runs (not Cursor), so the IDE stays free. Keep Docker Desktop running.

### A) All pending states (sequential)

**Windows**

```powershell
.\scrape_pending_states.ps1
```

Or double-click `RUN_SCRAPE_LOCAL.bat`.

Defaults: depth `20`, concurrency `2`, inactivity `15m`.  
Skips states that already have a non-empty `gmaps-output\pharmacies-XX.csv`.

### B) One state

```powershell
.\scrape_one_state.ps1 -State GA
.\scrape_one_state.ps1 -State CA -Force
```

### C) Force re-scrape (thin / outdated CSVs)

Backs up the old CSV under `gmaps-output\incomplete\`, then scrapes again:

```powershell
.\scrape_force_states.ps1 -States AK,CO,CT,DE
.\scrape_force_states.ps1 -States "FL,CA"
```

### D) Manual Docker one-liner

```powershell
docker run --rm --name gmaps-XX `
  -v "${PWD}\usa_pharmacy_queries_by_state\XX_StateName.txt:/queries.txt:ro" `
  -v "${PWD}\gmaps-output:/out" `
  google-maps-scraper:local `
  -input /queries.txt `
  -results /out/pharmacies-XX.csv `
  -depth 20 -c 2 -exit-on-inactivity 15m
```

---

## Post-process (clean CSVs)

```powershell
python postprocess_pharmacies.py "gmaps-output\pharmacies-AZ.csv"
python postprocess_pharmacies.py "gmaps-output\pharmacies-AZ.csv" -o "gmaps-output\cleaned\pharmacies-AZ-clean.csv"
python postprocess_pharmacies.py "gmaps-output\pharmacies-*.csv" --outdir "gmaps-output\cleaned"
```

Keeps pharmacy-like categories and **dedupes by `place_id`**.  
Pending / force scripts usually call this automatically after each state.

---

## Outputs

| Path | Contents |
|------|----------|
| `gmaps-output/pharmacies-XX.csv` | Raw Maps scrape |
| `gmaps-output/cleaned/pharmacies-XX-clean.csv` | Filtered + deduped |
| `gmaps-output/scrape-pending-states.log` | Pending scrape log |
| `gmaps-output/scrape-force-states.log` | Force scrape log |
| `gmaps-output/incomplete/` | Old CSVs before force redo |

---

## Develop the Go scraper

Only needed if you change scraper source code (not required for pharmacy CSV runs).

```bash
go mod download
go build -o bin/google_maps_scraper .

# Tests & quality
make test
make test-cover
make lint
make vet
make format
make vuln
```

Pre-commit (optional):

```bash
pip install pre-commit   # only for this hook tool
pre-commit install
```

See [AGENTS.md](AGENTS.md) for style rules.

---

## Coverage guidance

| Situation | Action |
|-----------|--------|
| New machine / first run | Build image → generate queries → `scrape_pending_states.ps1` |
| State looks too thin | Ensure ZIP overlay exists → regenerate → `scrape_force_states.ps1 -States XX` |
| Dense state (CA, TX, FL, NY, …) | ZIP overlays from `build_zip_overlays.py` |
| Arizona | Uses curated `data/zip_overlays/AZ_full_queries.txt` — do not overwrite lightly |
| Mark state as done | Add abbr to `SKIP_STATES` in `generate_usa_pharmacy_queries.py`, then regenerate |

**Why ZIP overlays?** Google Maps often caps results around ~120 per county search. Dense metros need ZIP-level queries for full coverage.

---

## Check progress

```powershell
docker ps
Get-Content gmaps-output\scrape-pending-states.log -Tail 20
Get-Content gmaps-output\scrape-force-states.log -Tail 20

# Approximate row count (minus header)
(Get-Content gmaps-output\pharmacies-GA.csv | Measure-Object -Line).Lines - 1
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `Docker is not running` | Start Docker Desktop and wait until ready |
| Playwright / browser errors with Hub image | Use **`google-maps-scraper:local`** only |
| State skipped (“already has N rows”) | `.\scrape_one_state.ps1 -State XX -Force` or `scrape_force_states.ps1` |
| Low row counts on dense states | Rebuild ZIP overlays + force re-scrape |
| Regenerating queries mid-scrape | Use `--keep-existing` so folders are not wiped |
| Two heavy scrapes at once | Let one finish; avoid many parallel `gmaps-*` containers |
| Force script arg parsing | Use `-States "AK,CO,CT"` (quoted) if needed |

---

## Quick start checklist (new developer)

1. [ ] Install Docker Desktop + Python 3.10+
2. [ ] Clone repo and `cd` into it
3. [ ] `docker build -t google-maps-scraper:local .`
4. [ ] `python build_zip_overlays.py` (if overlays missing / outdated)
5. [ ] `python generate_usa_pharmacy_queries.py` (if query files missing)
6. [ ] `.\scrape_pending_states.ps1` (or force specific states)
7. [ ] Check `gmaps-output\` and `gmaps-output\cleaned\`

---

## License

Same as upstream (MIT).  
Upstream project: https://github.com/gosom/google-maps-scraper
