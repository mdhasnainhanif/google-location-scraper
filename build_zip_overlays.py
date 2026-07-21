#!/usr/bin/env python3
"""
Build ZIP micro-targeting overlays so dense counties are scraped by ZIP
instead of whole-county searches (Google Maps ~120-result scroll cap).

Reads:  data/zip_county_geo.csv
Writes: data/zip_overlays/{ST}_zips.txt
        data/zip_overlays/{ST}_exclude_counties.txt

Does NOT overwrite states that already have a curated {ST}_full_queries.txt
(e.g. Arizona).

Usage:
  python build_zip_overlays.py
  python build_zip_overlays.py --states CO,CT,DE,AK
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GEO_CSV = ROOT / "data" / "zip_county_geo.csv"
OUT_DIR = ROOT / "data" / "zip_overlays"

# Small / dense states: ZIP-target every county.
ZIP_ALL_STATES = {"CT", "DE", "RI", "HI", "NJ", "MA", "MD"}

# Minimum ZIPs in a county before switching that county to ZIP searches.
AUTO_ZIP_MIN_DEFAULT = 12

# Always ZIP-target these cores (matched after stripping County/Borough/...).
FORCE_ZIP_CORES: dict[str, set[str]] = {
    "AK": {
        "anchorage",
        "fairbanks north star",
        "matanuska-susitna",
        "kenai peninsula",
        "juneau",
    },
    "CO": {
        "denver",
        "arapahoe",
        "jefferson",
        "adams",
        "el paso",
        "boulder",
        "douglas",
        "weld",
        "larimer",
        "pueblo",
        "mesa",
        "broomfield",
    },
    "CA": {
        "los angeles",
        "san diego",
        "orange",
        "riverside",
        "san bernardino",
        "santa clara",
        "alameda",
        "sacramento",
        "contra costa",
        "fresno",
        "kern",
        "san francisco",
        "ventura",
        "san mateo",
    },
    "FL": {
        "miami-dade",
        "broward",
        "palm beach",
        "hillsborough",
        "orange",
        "duval",
        "pinellas",
        "lee",
        "polk",
        "brevard",
        "volusia",
        "pasco",
        "seminole",
        "sarasota",
    },
    "TX": {
        "harris",
        "dallas",
        "tarrant",
        "bexar",
        "travis",
        "collin",
        "denton",
        "hidalgo",
        "el paso",
        "fort bend",
        "montgomery",
        "williamson",
    },
    "NY": {
        "kings",
        "queens",
        "new york",
        "bronx",
        "richmond",
        "nassau",
        "suffolk",
        "westchester",
        "erie",
        "monroe",
        "onondaga",
    },
    "IL": {"cook", "dupage", "lake", "will", "kane"},
    "PA": {"philadelphia", "allegheny", "montgomery", "bucks", "delaware"},
    "OH": {"cuyahoga", "franklin", "hamilton", "summit", "montgomery"},
    "GA": {"fulton", "gwinnett", "dekalb", "cobb", "chatham"},
    "NC": {"mecklenburg", "wake", "guilford", "forsyth"},
    "WA": {"king", "pierce", "snohomish", "spokane"},
    "MI": {"wayne", "oakland", "macomb", "kent"},
    "VA": {"fairfax", "prince william", "loudoun", "chesterfield", "henrico"},
}

# Map geo-data county cores -> FIPS locality display names when they differ.
GEO_TO_FIPS_CORE: dict[str, dict[str, str]] = {
    "AK": {
        "anchorage borough": "anchorage",
        "juneau borough": "juneau",
        "sitka borough": "sitka",
        "yakutat borou": "yakutat",
        "wrangell-petersburg census area": "petersburg",
        "prince of wales-outer ketchikan census": "prince of wales-hyder",
    },
}


def core_name(name: str) -> str:
    """Strip legal suffix so 'Denver County' and 'Denver' match."""
    s = name.strip().lower()
    s = re.sub(r"\s+", " ", s)
    suffixes = (
        " city and borough",
        " census area",
        " municipality",
        " borough",
        " parish",
        " county",
        " city",
    )
    for suf in suffixes:
        if s.endswith(suf):
            s = s[: -len(suf)].strip()
            break
    return s


def load_fips_localities() -> dict[str, list[str]]:
    """state_abbr -> list of full locality names from FIPS master."""
    path = ROOT / "data" / "state_and_county_fips_master.csv"
    by: dict[str, list[str]] = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            fips = (row.get("fips") or "").strip()
            name = (row.get("name") or "").strip()
            state = (row.get("state") or "").strip().upper()
            if not fips or not name or fips.endswith("000"):
                continue
            # Title-case independent cities like generator does
            if name.endswith(" city") and not name.endswith("City and Borough"):
                name = name[: -len(" city")] + " City"
            by[state].append(name)
    return by


def load_geo_zips() -> dict[str, dict[str, set[str]]]:
    """state_abbr -> geo_county_name -> set(zips)."""
    if not GEO_CSV.exists():
        raise FileNotFoundError(
            f"Missing {GEO_CSV}\n"
            "Download:\n"
            "  https://raw.githubusercontent.com/scpike/us-state-county-zip/master/geo-data.csv"
        )
    by: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    with GEO_CSV.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            abbr = (row.get("state_abbr") or "").strip().upper()
            county = (row.get("county") or "").strip()
            z = (row.get("zipcode") or "").strip()
            if abbr and county and z.isdigit() and len(z) == 5:
                by[abbr][county].add(z)
    return by


def resolve_fips_name(abbr: str, geo_county: str, fips_names: list[str]) -> str | None:
    """Match a geo county string to a FIPS locality display name."""
    geo_core = core_name(geo_county)
    remap = GEO_TO_FIPS_CORE.get(abbr, {})
    geo_core = remap.get(geo_county.strip().lower(), remap.get(geo_core, geo_core))

    by_core = {core_name(n): n for n in fips_names}
    if geo_core in by_core:
        return by_core[geo_core]

    # Fuzzy: geo core contained in fips core or vice versa
    for fc, full in by_core.items():
        if geo_core == fc or geo_core.startswith(fc) or fc.startswith(geo_core):
            return full
    return None


def pick_dense_counties(
    abbr: str,
    geo_counties: dict[str, set[str]],
    fips_names: list[str],
) -> tuple[list[str], list[str]]:
    """
    Returns (exclude_fips_names, zip_list).
    """
    force_cores = {c.lower() for c in FORCE_ZIP_CORES.get(abbr, set())}
    min_zips = 1 if abbr in ZIP_ALL_STATES else AUTO_ZIP_MIN_DEFAULT

    exclude: list[str] = []
    zips: set[str] = set()
    seen_excl: set[str] = set()

    for geo_name, zip_set in geo_counties.items():
        fips_name = resolve_fips_name(abbr, geo_name, fips_names)
        if not fips_name:
            continue
        core = core_name(fips_name)
        use = (len(zip_set) >= min_zips) or (core in force_cores)
        if not use:
            continue
        if fips_name.lower() not in seen_excl:
            exclude.append(fips_name)
            seen_excl.add(fips_name.lower())
        zips.update(zip_set)

    # Also force cores that failed geo match? try direct fips names
    for force in force_cores:
        matched = False
        for fn in fips_names:
            if core_name(fn) == force:
                matched = True
                if fn.lower() not in seen_excl:
                    # no zips from geo — still exclude only if we have zips
                    pass
                break
        _ = matched

    return sorted(exclude, key=str.lower), sorted(zips)


def write_overlay(abbr: str, exclude: list[str], zips: list[str]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    excl_path = OUT_DIR / f"{abbr}_exclude_counties.txt"
    zips_path = OUT_DIR / f"{abbr}_zips.txt"

    excl_path.write_text(
        "\n".join(exclude) + ("\n" if exclude else ""),
        encoding="utf-8",
    )
    zips_path.write_text(
        "\n".join(zips) + ("\n" if zips else ""),
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Build ZIP overlays for dense counties")
    parser.add_argument(
        "--states",
        default="",
        help="Comma-separated state abbrs (default: all 50)",
    )
    args = parser.parse_args()

    only = {s.strip().upper() for s in args.states.split(",") if s.strip()}

    fips = load_fips_localities()
    geo = load_geo_zips()

    print("=" * 72)
    print("ZIP overlay builder (Maps ~120-cap bypass)")
    print("=" * 72)

    states = sorted(fips.keys()) if not only else sorted(only)
    built = 0
    skipped_full = 0

    for abbr in states:
        full = OUT_DIR / f"{abbr}_full_queries.txt"
        if full.exists():
            print(f"  [{abbr}] skip — has {full.name} (curated)")
            skipped_full += 1
            continue

        geo_counties = geo.get(abbr, {})
        fips_names = fips.get(abbr, [])
        if not geo_counties or not fips_names:
            print(f"  [{abbr}] skip — no geo/fips data")
            continue

        exclude, zips = pick_dense_counties(abbr, geo_counties, fips_names)
        if not zips:
            print(f"  [{abbr}] skip — no dense counties")
            continue

        write_overlay(abbr, exclude, zips)
        built += 1
        print(
            f"  [{abbr}] exclude={len(exclude):3d} counties  "
            f"zips={len(zips):4d}  -> {abbr}_zips.txt"
        )

    print()
    print(f"Built overlays: {built}  |  skipped curated: {skipped_full}")
    print(f"Output: {OUT_DIR}")
    print("Next: python generate_usa_pharmacy_queries.py")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
