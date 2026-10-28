# Developer Setup Guide

Guide for developers joining this fork of [gosom/google-maps-scraper](https://github.com/gosom/google-maps-scraper).

This fork adds an **overnight batch pipeline** on top of the upstream Google Maps scraper: Docker per-state runs, SQLite checkpoints, and CSV dedupe.

| You want… | Go here |
|-----------|---------|
| Configure and run overnight scrapes | [OVERNIGHT.md](OVERNIGHT.md) + this file |
| Upstream CLI / Web UI / REST API | [README.md](README.md) |
| Go coding conventions | [AGENTS.md](AGENTS.md) |
| SaaS / multi-user platform | [docs/saas.md](docs/saas.md) |

---

## Dependencies

### Runtime (required for batch scrapes)

| Dependency | Version | Why |
|------------|---------|-----|
| **Docker Desktop** | Latest stable, running | Runs the scraper (Playwright + Chromium) |
| **Python** | 3.10+ | Query generation + CSV post-processing |
| **PowerShell** | 5.1+ (Windows) | Scrape orchestration scripts |
| **Disk space** | Several GB free | Docker image + CSV outputs |

Pipeline helper scripts use the **standard library only** (`csv`, `pathlib`, `argparse`, …).  
There is **no** `requirements.txt` and **no** `pip install` step for those scripts.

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

## Project layout (batch workflow)

```text
google-maps-scraper/
├── overnight_pipeline.ps1             # Main unattended runner
├── postprocess_places.py              # Place ID dedupe
├── db_store.py                        # SQLite progress + imports
├── RUN_OVERNIGHT.bat                  # Windows launcher
├── queries/                           # Per-dataset {ST}_*.txt query lists
└── gmaps-output/
    ├── datasets.db
    ├── pipeline_checkpoint.json
    └── overnight_pipeline.log
```

See [OVERNIGHT.md](OVERNIGHT.md) for configuring `$datasets` in `overnight_pipeline.ps1`.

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

### 4. Configure datasets

Add entries to `$datasets` in `overnight_pipeline.ps1` and create matching query files under `queries/<QueryDir>/`.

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

Prefer a **local PowerShell / Terminal** for long runs. Keep Docker Desktop running.

```powershell
.\overnight_pipeline.ps1 -DeadlineHours 72 -Concurrency 4
```

Or double-click `RUN_OVERNIGHT.bat`.

---

## Post-process (clean CSVs)

```powershell
python postprocess_places.py --dataset my_dataset "gmaps-output\my_dataset\my_dataset-TX.csv"
```

**Dedupes by `place_id`** (no category filtering). The overnight pipeline runs this after each state.

---

## Outputs

| Path | Contents |
|------|----------|
| `gmaps-output/{prefix}-XX.csv` | Raw Maps scrape |
| `gmaps-output/.../cleaned/{prefix}-XX-clean.csv` | Deduped |
| `gmaps-output/overnight_pipeline.log` | Pipeline log |
| `gmaps-output/datasets.db` | Places + progress |

---

## Develop the Go scraper

Only needed if you change scraper source code (not required for CSV batch runs).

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

## Check progress

```powershell
docker ps
python db_store.py status
Get-Content gmaps-output\overnight_pipeline.log -Tail 30
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `Docker is not running` | Start Docker Desktop and wait until ready |
| Playwright / browser errors with Hub image | Use **`google-maps-scraper:local`** only |
| Pipeline exits immediately | Add entries to `$datasets` in `overnight_pipeline.ps1` |
| Two heavy scrapes at once | Let one finish; avoid many parallel `gmaps-*` containers |

---

## Quick start checklist (new developer)

1. [ ] Install Docker Desktop + Python 3.10+
2. [ ] Clone repo and `cd` into it
3. [ ] `docker build -t google-maps-scraper:local .`
4. [ ] Configure `$datasets` + query files (see [OVERNIGHT.md](OVERNIGHT.md))
5. [ ] `.\overnight_pipeline.ps1` or `RUN_OVERNIGHT.bat`
6. [ ] `python db_store.py status` and check `gmaps-output\`

---

## License

Same as upstream (MIT).  
Upstream project: https://github.com/gosom/google-maps-scraper
