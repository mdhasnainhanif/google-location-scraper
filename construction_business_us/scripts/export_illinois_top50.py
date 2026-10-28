#!/usr/bin/env python3
"""Keep top 50 complete Illinois leads (WhatsApp-verified first); backup the rest."""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from construction_business_us.export import rewrite_xlsx_from_csv
from construction_business_us.settings import load_settings


def _valid_email(email: str) -> bool:
    em = (email or "").strip()
    if not em or "@" not in em:
        return False
    low = em.lower()
    if ".png" in low or "2x.png" in low:
        return False
    return True


def _base_fields_ok(row: dict[str, str]) -> bool:
    for key in (
        "Business Name",
        "Website",
        "Phone Number",
        "Facebook ID Link",
        "Instagram ID Link",
        "US State",
        "County Name",
    ):
        if not (row.get(key) or "").strip():
            return False
    return True


def _on_whatsapp(name: str, verify: dict[str, dict[str, str]]) -> bool:
    v = verify.get(name.strip(), {})
    return v.get("Phone On WhatsApp") == "yes" or v.get("WhatsApp Col On WhatsApp") == "yes"


def _completeness_score(row: dict[str, str]) -> int:
    score = 0
    if _valid_email(row.get("Email", "")):
        score += 10
    if (row.get("WhatsApp Number") or "").strip():
        score += 5
    return score


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=REPO / "construction_business_us/config_illinois.yaml")
    parser.add_argument("--limit", type=int, default=50)
    args = parser.parse_args()

    settings = load_settings(args.config)
    csv_path = settings.output_csv
    verify_path = settings.output_dir / "whatsapp_registered_check.csv"

    if not csv_path.exists():
        print(f"Missing {csv_path}")
        return 1

    leads = list(csv.DictReader(open(csv_path, encoding="utf-8")))
    cols = list(leads[0].keys()) if leads else settings.output_columns

    verify: dict[str, dict[str, str]] = {}
    if verify_path.exists():
        for row in csv.DictReader(open(verify_path, encoding="utf-8")):
            n = (row.get("Business Name") or "").strip()
            if n:
                verify[n] = row

    wa_leads: list[dict[str, str]] = []
    for row in leads:
        name = (row.get("Business Name") or "").strip()
        if not _on_whatsapp(name, verify):
            continue
        if not _base_fields_ok(row):
            continue
        if not (row.get("WhatsApp Number") or "").strip():
            continue
        wa_leads.append(row)

    wa_leads.sort(key=lambda r: (r.get("Business Name") or "").lower())
    wa_names = {(r.get("Business Name") or "").strip() for r in wa_leads}

    others: list[dict[str, str]] = []
    for row in leads:
        name = (row.get("Business Name") or "").strip()
        if name in wa_names:
            continue
        if not _base_fields_ok(row):
            continue
        if not _valid_email(row.get("Email", "")):
            continue
        others.append(row)

    others.sort(
        key=lambda r: (-_completeness_score(r), (r.get("Business Name") or "").lower())
    )

    limit = args.limit
    need = max(0, limit - len(wa_leads))
    selected = wa_leads + others[:need]
    selected_names = {(r.get("Business Name") or "").strip() for r in selected}
    removed = [r for r in leads if (r.get("Business Name") or "").strip() not in selected_names]

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_all = settings.output_dir / f"illinois_leads_backup_full_{ts}.csv"
    backup_removed = settings.output_dir / f"illinois_leads_backup_removed_{ts}.csv"

    shutil.copy2(csv_path, backup_all)

    with open(backup_removed, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(removed)

    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(selected)

    rewrite_xlsx_from_csv(csv_path, settings.output_xlsx, settings.output_columns)

    print(f"Selected {len(selected)} leads ({len(wa_leads)} WhatsApp-verified at top).")
    print(f"Removed from main file (backed up): {len(removed)} rows.")
    print(f"Full snapshot: {backup_all}")
    print(f"Removed-only backup: {backup_removed}")
    print(f"Main export: {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
