#!/usr/bin/env python3
"""Sort leads CSV: WhatsApp-registered first; fill WhatsApp Number from verify report."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from construction_business_us.export import rewrite_xlsx_from_csv
from construction_business_us.settings import load_settings
from construction_business_us.social import normalize_whatsapp


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=REPO / "construction_business_us/config_illinois.yaml")
    parser.add_argument(
        "--verify-csv",
        type=Path,
        default=None,
        help="whatsapp_registered_check.csv (default: output_dir/whatsapp_registered_check.csv)",
    )
    args = parser.parse_args()

    settings = load_settings(args.config)
    verify_path = args.verify_csv or (settings.output_dir / "whatsapp_registered_check.csv")
    if not verify_path.exists():
        print(f"Missing verify report: {verify_path}")
        return 1

    verify_by_name: dict[str, dict[str, str]] = {}
    with open(verify_path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            name = (row.get("Business Name") or "").strip()
            if name:
                verify_by_name[name] = row

    leads = list(csv.DictReader(open(settings.output_csv, encoding="utf-8")))
    cols = list(leads[0].keys()) if leads else settings.output_columns

    updated = 0
    on_wa = 0
    for lead in leads:
        name = (lead.get("Business Name") or "").strip()
        v = verify_by_name.get(name, {})
        ph_st = (v.get("Phone On WhatsApp") or "").strip().lower()
        wa_st = (v.get("WhatsApp Col On WhatsApp") or "").strip().lower()
        ph = (v.get("Phone Number") or lead.get("Phone Number") or "").strip()
        wa_col = (v.get("WhatsApp Number") or lead.get("WhatsApp Number") or "").strip()

        has_wa = ph_st == "yes" or wa_st == "yes"
        lead["_sort_rank"] = 0 if has_wa else 1
        if has_wa:
            on_wa += 1

        new_wa = ""
        if wa_st == "yes" and wa_col:
            new_wa = normalize_whatsapp(wa_col) or wa_col
        elif ph_st == "yes" and ph:
            new_wa = normalize_whatsapp(ph) or ph

        if new_wa:
            old = (lead.get("WhatsApp Number") or "").strip()
            if old != new_wa:
                updated += 1
            lead["WhatsApp Number"] = new_wa

    leads.sort(key=lambda r: (r.get("_sort_rank", 1), (r.get("Business Name") or "").lower()))
    for lead in leads:
        lead.pop("_sort_rank", None)

    with open(settings.output_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(leads)

    rewrite_xlsx_from_csv(settings.output_csv, settings.output_xlsx, settings.output_columns)
    print(f"Sorted {len(leads)} leads — {on_wa} with WhatsApp on top.")
    print(f"Updated WhatsApp Number column on {updated} rows.")
    print(f"Wrote {settings.output_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
