"""Rebuild dedupe keys from existing CSV on resume."""

from __future__ import annotations

import csv
from pathlib import Path

from construction_business_us.dedupe import domain_from_url, normalize_address_key, normalize_business_name, normalize_phone
from construction_business_us.progress import ProgressState
def sync_progress_from_csv(csv_path: Path, progress: ProgressState) -> None:
    if not csv_path.exists():
        return
    with open(csv_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ph = normalize_phone(row.get("Phone Number", ""))
            if ph:
                progress.seen_phones.add(ph)
            dom = domain_from_url(row.get("Website", ""))
            if dom:
                progress.seen_domains.add(dom)
            key = f"{normalize_business_name(row.get('Business Name', ''))}|{normalize_address_key(row.get('Full Address / Location', ''))}"
            if key.strip("|"):
                progress.seen_name_addr.add(key)
            county = (row.get("County Name") or row.get("County") or "").strip()
            if county:
                progress.county_lead_counts[county] = progress.county_lead_counts.get(county, 0) + 1
    progress.saved_leads = sum(progress.county_lead_counts.values())
