#!/usr/bin/env python3
"""
Post-process scraped pharmacy CSVs:
  1) Keep primary categories: Pharmacy, Drug store (case-insensitive)
  2) Deduplicate by place_id (fallback: link / cid)
  3) Keep core fields: title, address, phone, website, category, place_id, ...

Usage (local terminal, not Cursor):
  python postprocess_pharmacies.py gmaps-output/pharmacies-AZ.csv
  python postprocess_pharmacies.py gmaps-output/pharmacies-AZ.csv -o gmaps-output/pharmacies-AZ-clean.csv
  python postprocess_pharmacies.py gmaps-output/pharmacies-*.csv --outdir gmaps-output/cleaned
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

# Primary Google Maps categories to keep
ALLOWED_CATEGORIES = {
    "pharmacy",
    "drug store",
    "drugstore",
    "medical clinic",  # sometimes used for dispensaries
}

# Prefer these exact labels; others in ALLOWED still pass via substring rules
PREFERRED_SUBSTRINGS = (
    "pharmacy",
    "drug store",
    "drugstore",
    "dispensary",
)


def normalize_category(value: str) -> str:
    return (value or "").strip().lower()


def is_pharmacy_category(category: str) -> bool:
    cat = normalize_category(category)
    if not cat:
        return False
    if cat in ALLOWED_CATEGORIES:
        return True
    return any(s in cat for s in PREFERRED_SUBSTRINGS)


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
    # Last resort: name + address
    title = (row.get("title") or "").strip().lower()
    address = (row.get("address") or "").strip().lower()
    return f"nameaddr:{title}|{address}"


CORE_FIELDS = [
    "input_id",
    "link",
    "title",
    "category",
    "address",
    "phone",
    "website",
    "place_id",
    "cid",
    "latitude",
    "longitude",
    "review_count",
    "review_rating",
    "status",
]


def process_file(src: Path, dst: Path) -> tuple[int, int, int]:
    with src.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise ValueError(f"No header in {src}")
        rows = list(reader)
        fieldnames = list(reader.fieldnames)

    # Ensure core fields exist in output order, then any extras
    out_fields: list[str] = []
    for f in CORE_FIELDS:
        if f in fieldnames and f not in out_fields:
            out_fields.append(f)
    for f in fieldnames:
        if f not in out_fields:
            out_fields.append(f)

    kept: list[dict[str, str]] = []
    seen: set[str] = set()
    filtered_cat = 0
    filtered_dup = 0

    for row in rows:
        if not is_pharmacy_category(row.get("category", "")):
            filtered_cat += 1
            continue
        key = dedupe_key(row)
        if key in seen:
            filtered_dup += 1
            continue
        if key.endswith(":") or key in ("place_id:", "cid:", "link:", "nameaddr:|"):
            # empty key — still keep first occurrence under a synthetic key
            key = f"row:{len(kept)}"
        seen.add(key)
        kept.append(row)

    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=out_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(kept)

    return len(rows), len(kept), filtered_dup


def main() -> int:
    parser = argparse.ArgumentParser(description="Filter + Place ID dedupe pharmacy CSVs")
    parser.add_argument("inputs", nargs="+", help="Input CSV path(s) or glob")
    parser.add_argument("-o", "--output", help="Single output file (only if one input)")
    parser.add_argument("--outdir", help="Directory for cleaned outputs")
    parser.add_argument(
        "--keep-all-categories",
        action="store_true",
        help="Only dedupe; do not filter by category",
    )
    args = parser.parse_args()

    paths: list[Path] = []
    for pattern in args.inputs:
        p = Path(pattern)
        if any(ch in pattern for ch in "*?[]"):
            paths.extend(sorted(Path().glob(pattern)))
        elif p.exists():
            paths.append(p)
        else:
            print(f"WARNING: not found: {pattern}", file=sys.stderr)

    if not paths:
        print("No input files found.", file=sys.stderr)
        return 1

    if args.output and len(paths) > 1:
        print("ERROR: -o/--output only allowed with a single input file", file=sys.stderr)
        return 1

    global is_pharmacy_category  # noqa: PLW0603 — optional bypass
    if args.keep_all_categories:
        def is_pharmacy_category(_category: str) -> bool:  # type: ignore[misc]
            return True

    print("Place ID dedupe: ON")
    print("Category filter:", "OFF" if args.keep_all_categories else "Pharmacy / Drug store (+ related)")
    print()

    for src in paths:
        if args.output:
            dst = Path(args.output)
        elif args.outdir:
            dst = Path(args.outdir) / f"{src.stem}-clean.csv"
        else:
            dst = src.with_name(f"{src.stem}-clean.csv")

        total, kept, dups = process_file(src, dst)
        print(f"{src.name}: {total} -> {kept} kept ({dups} dupes removed) => {dst}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
