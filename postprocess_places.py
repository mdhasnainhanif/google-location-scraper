#!/usr/bin/env python3
"""
Place-ID dedupe for scraped Google Maps CSVs (no category filtering).

Usage:
  python postprocess_places.py --dataset my_dataset gmaps-output/my_dataset-AK.csv
  python postprocess_places.py --dataset my_dataset raw.csv -o clean.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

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


def process_file(src: Path, dst: Path) -> tuple[int, int, int]:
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
    parser.add_argument(
        "--dataset",
        default="places",
        help="Label for logs only (dedupe is category-agnostic)",
    )
    parser.add_argument("inputs", nargs="+")
    parser.add_argument("-o", "--output")
    parser.add_argument("--outdir")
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
        total, kept, dups = process_file(src, dst)
        print(f"{src.name}: {total} -> {kept} kept ({dups} dupes) => {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
