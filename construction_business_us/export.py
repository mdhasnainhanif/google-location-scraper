"""Incremental CSV/XLSX export."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook

from construction_business_us.settings import OUTPUT_COLUMNS


def save_lead(
    csv_path: Path,
    xlsx_path: Path,
    row: dict[str, Any],
    *,
    columns: list[str] | None = None,
    write_xlsx: bool = True,
) -> None:
    cols = columns or OUTPUT_COLUMNS
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not csv_path.exists()
    with open(csv_path, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        if write_header:
            w.writeheader()
        w.writerow({col: row.get(col, "") for col in cols})

    if write_xlsx:
        _append_xlsx(xlsx_path, row, cols)


def _append_xlsx(path: Path, row: dict[str, Any], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        wb = load_workbook(path)
        ws = wb.active
    else:
        wb = Workbook()
        ws = wb.active
        ws.title = "Leads"
        ws.append(columns)
    ws.append([row.get(col, "") for col in columns])
    wb.save(path)


def rewrite_xlsx_from_csv(
    csv_path: Path, xlsx_path: Path, columns: list[str] | None = None
) -> None:
    """Rebuild xlsx from csv (clean sheet)."""
    if not csv_path.exists():
        return
    wb = Workbook()
    ws = wb.active
    ws.title = "Leads"
    with open(csv_path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        cols = columns or list(reader.fieldnames or OUTPUT_COLUMNS)
        ws.append(cols)
        for row in reader:
            ws.append([row.get(col, "") for col in cols])
    wb.save(xlsx_path)
