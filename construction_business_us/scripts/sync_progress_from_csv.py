#!/usr/bin/env python3
"""Rebuild progress.json dedupe state from texas_leads.csv (for Docker resume)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from construction_business_us.export import rewrite_xlsx_from_csv
from construction_business_us.progress import ProgressState, load_progress, save_progress
from construction_business_us.resume_sync import sync_progress_from_csv
from construction_business_us.settings import load_settings


def main() -> None:
    settings = load_settings()
    existing = load_progress(settings.progress_file)
    progress = ProgressState(
        counties_pass1_done=list(existing.counties_pass1_done),
        counties_pass2_done=list(existing.counties_pass2_done),
        skip_reasons=dict(existing.skip_reasons),
    )
    sync_progress_from_csv(settings.output_csv, progress)
    save_progress(settings.progress_file, progress)
    rewrite_xlsx_from_csv(settings.output_csv, settings.output_xlsx)
    print(f"Synced {progress.saved_leads} leads into {settings.progress_file}")


if __name__ == "__main__":
    main()
