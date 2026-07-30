#!/usr/bin/env python3
"""
Generate Google Maps queries for pharmacies / police_stations / volunteer_centers.

Police & volunteer use multiple search phrases per locality (and police also
uses city+county pairs from ZIP geo) so coverage approaches pharmacy density.

Usage:
  python generate_dataset_queries.py --dataset police_stations
  python generate_dataset_queries.py --dataset volunteer_centers
  python generate_dataset_queries.py --all --keep-existing
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_CSV = ROOT / "data" / "state_and_county_fips_master.csv"
ZIP_GEO_CSV = ROOT / "data" / "zip_county_geo.csv"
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

# Pharmacy: locality/ZIP × terms
# Police: multi-phrase county + city,county templates (merged, unique)
# Volunteer: multi-phrase per county
DATASETS: dict[str, dict] = {
    "pharmacies": {
        "mode": "terms",
        "terms": ["pharmacies", "drug store"],
        "use_zips": True,
        "query_root": ROOT / "queries" / "pharmacies",
    },
    "police_stations": {
        "mode": "police_expanded",
        "use_zips": False,
        "query_root": ROOT / "queries" / "police_stations",
        # city+county templates (city from zip_county_geo)
        "city_templates": [
            "Police Station in {city}, {county}, {state}",
            "Police Department in {city}, {county}, {state}",
            "Police Station near {city}, {county}, {state}",
        ],
        # county-level (FIPS locality) — also covers sheriff once per county
        "county_templates": [
            "Police Station in {county}, {state}",
            "Police Department in {county}, {state}",
            "Police Station near {county}, {state}",
            "Sheriff Office in {county}, {state}",
        ],
    },
    "volunteer_centers": {
        "mode": "volunteer_expanded",
        "use_zips": False,
        "query_root": ROOT / "queries" / "volunteer_centers",
        "county_templates": [
            "Volunteer Coordination Center in {county}, {state}",
            "Volunteer Center in {county}, {state}",
            "Disaster Volunteer Center in {county}, {state}",
            "Community Service Organization in {county}, {state}",
            "Nonprofit Organization in {county}, {state}",
            "Emergency Volunteer Organization in {county}, {state}",
            "Community Volunteer Center in {county}, {state}",
        ],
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


def county_label_from_geo(raw_county: str, state: str) -> str:
    """Normalize zip_county_geo county field to FIPS-style label."""
    c = (raw_county or "").strip()
    if not c:
        return ""
    low = c.lower()
    if low.endswith(
        (" county", " parish", " borough", " census area", " municipality", " city")
    ):
        return c
    if state == "LA":
        return f"{c} Parish"
    if state == "AK" and "borough" not in low and "census" not in low:
        return c  # keep as-is for AK oddities
    return f"{c} County"


def valid_city_name(city: str) -> bool:
    c = (city or "").strip()
    if len(c) < 2:
        return False
    low = c.lower()
    if low.startswith("zcta"):
        return False
    if re.fullmatch(r"\d+", c):
        return False
    return True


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


def load_city_county_pairs() -> dict[str, list[tuple[str, str]]]:
    """state -> unique (city, county_label) from zip_county_geo."""
    by_state: dict[str, list[tuple[str, str]]] = defaultdict(list)
    seen: set[tuple[str, str, str]] = set()
    if not ZIP_GEO_CSV.exists():
        return by_state
    with ZIP_GEO_CSV.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            state = (row.get("state_abbr") or "").strip().upper()
            city = (row.get("city") or "").strip()
            county_raw = (row.get("county") or "").strip()
            if state not in US_STATES or not valid_city_name(city):
                continue
            county = county_label_from_geo(county_raw, state)
            if not county:
                continue
            key = (state, city.lower(), county.lower())
            if key in seen:
                continue
            seen.add(key)
            by_state[state].append((city, county))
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


def uniq_queries(queries: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for q in queries:
        q = q.strip()
        if not q:
            continue
        key = q.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(q)
    return out


def build_pharmacy_queries(
    abbr: str, rows: list[dict[str, str]], terms: list[str], use_zips: bool
) -> list[str]:
    full_override = ZIP_OVERLAY_DIR / f"{abbr}_full_queries.txt"
    queries: list[str] = []

    if use_zips and full_override.exists():
        locs: list[str] = []
        for ln in full_override.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            m = re.match(r"^.+?\s+in\s+(.+)$", ln, re.I)
            if m:
                locs.append(m.group(1).strip())
        seen: set[str] = set()
        uniq_locs: list[str] = []
        for loc in locs:
            if loc.lower() not in seen:
                seen.add(loc.lower())
                uniq_locs.append(loc)
        for loc in uniq_locs:
            for term in terms:
                queries.append(f"{term} in {loc}")
        return uniq_queries(queries)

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
    return uniq_queries(queries)


def build_police_queries(
    abbr: str,
    rows: list[dict[str, str]],
    city_pairs: list[tuple[str, str]],
    cfg: dict,
) -> list[str]:
    queries: list[str] = []
    for rec in sorted(rows, key=lambda r: r["locality_name"].lower()):
        county = rec["locality_name"]
        for tmpl in cfg["county_templates"]:
            queries.append(tmpl.format(county=county, state=abbr, city=county))
    for city, county in sorted(city_pairs, key=lambda x: (x[1].lower(), x[0].lower())):
        for tmpl in cfg["city_templates"]:
            queries.append(tmpl.format(city=city, county=county, state=abbr))
    return uniq_queries(queries)


def build_volunteer_queries(abbr: str, rows: list[dict[str, str]], cfg: dict) -> list[str]:
    queries: list[str] = []
    for rec in sorted(rows, key=lambda r: r["locality_name"].lower()):
        county = rec["locality_name"]
        for tmpl in cfg["county_templates"]:
            queries.append(tmpl.format(county=county, state=abbr))
    return uniq_queries(queries)


def build_queries(
    abbr: str,
    rows: list[dict[str, str]],
    cfg: dict,
    city_by_state: dict[str, list[tuple[str, str]]],
) -> list[str]:
    mode = cfg.get("mode", "terms")
    if mode == "police_expanded":
        return build_police_queries(abbr, rows, city_by_state.get(abbr, []), cfg)
    if mode == "volunteer_expanded":
        return build_volunteer_queries(abbr, rows, cfg)
    return build_pharmacy_queries(abbr, rows, cfg["terms"], cfg.get("use_zips", False))


def write_dataset(
    dataset: str,
    keep_existing: bool,
    only: set[str],
    city_by_state: dict[str, list[tuple[str, str]]],
) -> None:
    cfg = DATASETS[dataset]
    out_root: Path = cfg["query_root"]
    # Do not rmtree — Docker may have query files bind-mounted. Overwrite per-state files.
    out_root.mkdir(parents=True, exist_ok=True)
    if not keep_existing and not only:
        for old in out_root.glob("*.txt"):
            try:
                old.unlink()
            except OSError:
                pass  # locked by docker; will overwrite below if possible

    by_state = load_localities()
    print(f"\n=== {dataset} -> {out_root} ===")
    if cfg.get("mode") == "terms":
        print(f"Terms: {', '.join(cfg['terms'])}")
    elif cfg.get("mode") == "police_expanded":
        print("Police: county templates + city/county templates (unique Place merge later)")
    else:
        print(f"Volunteer templates: {len(cfg['county_templates'])} per county")

    for abbr, state_name in US_STATES.items():
        if only and abbr not in only:
            continue
        rows = by_state.get(abbr, [])
        queries = build_queries(abbr, rows, cfg, city_by_state)
        base = f"{abbr}_{slug_state_name(state_name)}"
        qpath = out_root / f"{base}.txt"
        try:
            qpath.write_text("\n".join(queries) + ("\n" if queries else ""), encoding="utf-8")
            print(f"  [{abbr}] {len(queries):5d} queries -> {qpath.name}")
        except OSError as e:
            print(f"  [{abbr}] SKIP write (locked?): {e}", file=sys.stderr)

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

    city_by_state: dict[str, list[tuple[str, str]]] = {}
    if any(DATASETS[n].get("mode") == "police_expanded" for n in names):
        print("Loading city/county pairs from zip_county_geo.csv ...")
        city_by_state = load_city_county_pairs()
        print(f"  cities loaded for {len(city_by_state)} states")

    for name in names:
        # Police/volunteer: always rewrite query files for that dataset when selected
        keep = args.keep_existing and name == "pharmacies"
        write_dataset(name, keep, only, city_by_state)
    print("\nDone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
