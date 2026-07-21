#!/usr/bin/env python3
"""
Filter + Place-ID dedupe for scraped place CSVs (any dataset).

Usage:
  python postprocess_places.py --dataset pharmacies gmaps-output/pharmacies-AK.csv
  python postprocess_places.py --dataset police_stations raw.csv -o clean.csv
  python postprocess_places.py --dataset volunteer_centers raw.csv --outdir cleaned
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

FILTERS: dict[str, dict] = {
    "pharmacies": {
        "exact": {"pharmacy", "drug store", "drugstore"},
        "substrings": ("pharmacy", "drug store", "drugstore", "dispensary"),
    },
    "police_stations": {
        "exact": {
            "police department",
            "police station",
            "sheriff's office",
            "sheriff office",
            "state police department",
            "police",
        },
        "substrings": (
            "police",
            "sheriff",
            "constable",
            "public safety",
            "law enforcement",
            "highway patrol",
        ),
    },
    "volunteer_centers": {
        # Broader: keep if category OR title matches
        "exact": {
            "non-profit organization",
            "nonprofit organization",
            "charity",
            "community center",
            "volunteer organization",
        },
        "substrings": (
            "volunteer",
            "red cross",
            "emergency management",
            "disaster",
            "community center",
            "nonprofit",
            "non-profit",
            "charity",
            "humanitarian",
            "relief",
        ),
        "title_substrings": (
            "volunteer",
            "red cross",
            "emergency",
            "disaster",
            "community volunteer",
            "coordination",
        ),
    },
}

CORE_FIELDS = [
    "input_id", "link", "title", "category", "address", "phone", "website",
    "place_id", "cid", "latitude", "longitude", "review_count", "review_rating", "status",
]


def dedupe_key(row: dict[str, str]) -> str:
    place_id = (row.get("place_id") or "").strip()
    if place_id:
        return f"place_id:{place_id}"
    cid = (row.get("cid") or "").strip()
    if cid:
        return f"cid:{cid}"
    link = (row.get("link") or "").strip()
    if link:
        return f"link:{link}"
    title = (row.get("title") or "").strip().lower()
    address = (row.get("address") or "").strip().lower()
    return f"nameaddr:{title}|{address}"


def keep_row(dataset: str, row: dict[str, str], keep_all: bool) -> bool:
    if keep_all:
        return True
    cfg = FILTERS[dataset]
    cat = (row.get("category") or "").strip().lower()
    title = (row.get("title") or "").strip().lower()
    if cat in cfg["exact"]:
        return True
    if any(s in cat for s in cfg["substrings"]):
        return True
    for s in cfg.get("title_substrings", ()):
        if s in title:
            return True
    return False


def process_file(src: Path, dst: Path, dataset: str, keep_all: bool) -> tuple[int, int, int]:
    with src.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise ValueError(f"No header in {src}")
        rows = list(reader)
        fieldnames = list(reader.fieldnames)

    out_fields: list[str] = []
    for f in CORE_FIELDS:
        if f in fieldnames and f not in out_fields:
            out_fields.append(f)
    for f in fieldnames:
        if f not in out_fields:
            out_fields.append(f)

    kept: list[dict[str, str]] = []
    seen: set[str] = set()
    dups = 0
    for row in rows:
        if not keep_row(dataset, row, keep_all):
            continue
        key = dedupe_key(row)
        if key in seen:
            dups += 1
            continue
        if key.endswith(":") or key in ("place_id:", "cid:", "link:", "nameaddr:|"):
            key = f"row:{len(kept)}"
        seen.add(key)
        kept.append(row)

    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=out_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(kept)
    return len(rows), len(kept), dups


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True, choices=list(FILTERS.keys()))
    parser.add_argument("inputs", nargs="+")
    parser.add_argument("-o", "--output")
    parser.add_argument("--outdir")
    parser.add_argument("--keep-all-categories", action="store_true")
    args = parser.parse_args()

    paths: list[Path] = []
    for pattern in args.inputs:
        p = Path(pattern)
        if any(ch in pattern for ch in "*?[]"):
            paths.extend(sorted(Path().glob(pattern)))
        elif p.exists():
            paths.append(p)

    if not paths:
        print("No inputs", file=sys.stderr)
        return 1

    for src in paths:
        if args.output:
            dst = Path(args.output)
        elif args.outdir:
            dst = Path(args.outdir) / f"{src.stem}-clean.csv"
        else:
            dst = src.with_name(f"{src.stem}-clean.csv")
        total, kept, dups = process_file(src, dst, args.dataset, args.keep_all_categories)
        print(f"{src.name}: {total} -> {kept} kept ({dups} dupes) => {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
