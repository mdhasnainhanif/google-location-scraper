#!/usr/bin/env python3
"""Build import-ready Illinois leads workbook for Google Sheets."""

from __future__ import annotations

import csv
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from construction_business_us.settings import load_settings
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter


def main() -> int:
    settings = load_settings(REPO / "construction_business_us/config_illinois.yaml")
    src = settings.output_csv
    if not src.exists():
        print(f"Missing {src}")
        return 1

    rows = list(csv.DictReader(open(src, encoding="utf-8")))
    cols = list(rows[0].keys()) if rows else settings.output_columns

    out_dir = settings.output_dir
    xlsx_out = out_dir / "Illinois_Construction_Leads_Google_Sheet.xlsx"
    csv_out = out_dir / "Illinois_Construction_Leads_Google_Sheet.csv"

    with open(csv_out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    wb = Workbook()
    ws = wb.active
    ws.title = "Illinois Leads"
    ws.append(cols)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([row.get(c, "") for c in cols])
    ws.freeze_panes = "A2"
    for i, col in enumerate(cols, start=1):
        letter = get_column_letter(i)
        max_len = len(col)
        for row in rows[:200]:
            max_len = max(max_len, len(str(row.get(col, ""))))
        ws.column_dimensions[letter].width = min(48, max(12, max_len + 2))
    wb.save(xlsx_out)

    desktop = Path.home() / "Desktop" / "Illinois_Construction_Leads_50.xlsx"
    try:
        shutil.copy2(xlsx_out, desktop)
        print(f"Copied to Desktop: {desktop}")
    except OSError as e:
        print(f"Desktop copy skipped: {e}")

    print(f"Google import files:")
    print(f"  {xlsx_out}")
    print(f"  {csv_out}")
    print(f"Rows: {len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
