#!/usr/bin/env python3
"""
Generate Google Maps queries for pharmacies / police_stations / volunteer_centers.

Reuses FIPS localities + optional ZIP overlays (data/zip_overlays/).

Usage:
  python generate_dataset_queries.py --dataset pharmacies
  python generate_dataset_queries.py --dataset police_stations --keep-existing
  python generate_dataset_queries.py --all --keep-existing
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_CSV = ROOT / "data" / "state_and_county_fips_master.csv"
ZIP_OVERLAY_DIR = ROOT / "data" / "zip_overlays"

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}

# Search terms per dataset (each locality/ZIP gets every term)
DATASETS: dict[str, dict] = {
    "pharmacies": {
        "terms": ["pharmacies", "drug store"],
        "use_zips": True,
        "query_root": ROOT / "queries" / "pharmacies",
    },
    "police_stations": {
        "terms": [
            "police stations",
            "police department",
            "sheriff office",
            "sheriff department",
        ],
        # County-level is enough overnight; set True later for denser metros
        "use_zips": False,
        "query_root": ROOT / "queries" / "police_stations",
    },
    "volunteer_centers": {
        "terms": [
            "volunteer coordination centers",
            "volunteer organizations",
            "emergency volunteer centers",
            "disaster volunteer organizations",
            "volunteer resource center",
        ],
        "use_zips": False,
        "query_root": ROOT / "queries" / "volunteer_centers",
    },
}


def slug_state_name(state_name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", state_name).strip("_")


def normalize_place_name(place_name: str) -> str:
    name = place_name.strip()
    if name.endswith(" city") and not name.endswith("City and Borough"):
        name = name[: -len(" city")] + " City"
    return name


def classify_designation(place_name: str) -> str:
    name = place_name.strip().lower()
    if name.endswith(" parish"):
        return "Parish"
    if name.endswith(" census area"):
        return "Census Area"
    if name.endswith(" city and borough"):
        return "City and Borough"
    if name.endswith(" borough"):
        return "Borough"
    if name.endswith(" municipality"):
        return "Municipality"
    if name.endswith(" city"):
        return "Independent City"
    if name.endswith(" county"):
        return "County"
    return "Other"


def load_localities() -> dict[str, list[dict[str, str]]]:
    by_state: dict[str, list[dict[str, str]]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    with DATA_CSV.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames:
            reader.fieldnames = [f.strip() for f in reader.fieldnames]
        for row in reader:
            fips = (row.get("fips") or "").strip()
            name = (row.get("name") or "").strip()
            state = (row.get("state") or "").strip().upper()
            if not fips or not name or state not in US_STATES or fips.endswith("000"):
                continue
            display = normalize_place_name(name)
            key = (state, display.lower())
            if key in seen:
                continue
            seen.add(key)
            by_state[state].append(
                {
                    "fips": fips,
                    "locality_name": display,
                    "designation": classify_designation(name),
                }
            )
    return by_state


def load_zip_overlay(abbr: str) -> tuple[set[str], list[str]]:
    exclude: set[str] = set()
    zips: list[str] = []
    excl_path = ZIP_OVERLAY_DIR / f"{abbr}_exclude_counties.txt"
    if excl_path.exists():
        for line in excl_path.read_text(encoding="utf-8").splitlines():
            name = line.strip()
            if name and not name.startswith("#"):
                exclude.add(name.lower())
    zips_path = ZIP_OVERLAY_DIR / f"{abbr}_zips.txt"
    if zips_path.exists():
        seen: set[str] = set()
        for line in zips_path.read_text(encoding="utf-8").splitlines():
            z = line.strip()
            if z.isdigit() and len(z) == 5 and z not in seen:
                seen.add(z)
                zips.append(z)
    return exclude, zips


def build_queries(abbr: str, rows: list[dict[str, str]], terms: list[str], use_zips: bool) -> list[str]:
    # Curated full list only for pharmacies/AZ-style overrides
    full_override = ZIP_OVERLAY_DIR / f"{abbr}_full_queries.txt"
    queries: list[str] = []

    if use_zips and full_override.exists():
        # Rebuild from override locations with THIS dataset's terms
        locs: list[str] = []
        for ln in full_override.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            m = re.match(r"^.+?\s+in\s+(.+)$", ln, re.I)
            if m:
                locs.append(m.group(1).strip())
        # unique preserve order
        seen: set[str] = set()
        uniq_locs: list[str] = []
        for loc in locs:
            if loc.lower() not in seen:
                seen.add(loc.lower())
                uniq_locs.append(loc)
        for loc in uniq_locs:
            for term in terms:
                queries.append(f"{term} in {loc}")
        return queries

    exclude: set[str] = set()
    zips: list[str] = []
    if use_zips:
        exclude, zips = load_zip_overlay(abbr)

    rows_sorted = sorted(
        [r for r in rows if r["locality_name"].lower() not in exclude],
        key=lambda r: r["locality_name"].lower(),
    )
    for rec in rows_sorted:
        loc = f"{rec['locality_name']}, {abbr}"
        for term in terms:
            queries.append(f"{term} in {loc}")
    for z in zips:
        loc = f"{z}, {abbr}"
        for term in terms:
            queries.append(f"{term} in {loc}")
    return queries


def write_dataset(dataset: str, keep_existing: bool, only: set[str]) -> None:
    cfg = DATASETS[dataset]
    out_root: Path = cfg["query_root"]
    if out_root.exists() and not keep_existing and not only:
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    by_state = load_localities()
    print(f"\n=== {dataset} -> {out_root} ===")
    print(f"Terms: {', '.join(cfg['terms'])}")

    for abbr, state_name in US_STATES.items():
        if only and abbr not in only:
            continue
        rows = by_state.get(abbr, [])
        queries = build_queries(abbr, rows, cfg["terms"], cfg["use_zips"])
        base = f"{abbr}_{slug_state_name(state_name)}"
        qpath = out_root / f"{base}.txt"
        qpath.write_text("\n".join(queries) + ("\n" if queries else ""), encoding="utf-8")
        print(f"  [{abbr}] {len(queries):5d} queries -> {qpath.name}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset",
        choices=list(DATASETS.keys()),
        help="One dataset to generate",
    )
    parser.add_argument("--all", action="store_true", help="Generate all datasets")
    parser.add_argument("--keep-existing", action="store_true")
    parser.add_argument("--only", default="", help="Comma states e.g. AK,CO")
    args = parser.parse_args()

    if not args.all and not args.dataset:
        print("Use --dataset NAME or --all", file=sys.stderr)
        return 1

    only = {s.strip().upper() for s in args.only.split(",") if s.strip()}
    names = list(DATASETS.keys()) if args.all else [args.dataset]
    for name in names:
        write_dataset(name, args.keep_existing, only)
    print("\nDone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
