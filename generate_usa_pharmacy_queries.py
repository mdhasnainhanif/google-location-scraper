#!/usr/bin/env python3
"""
Generate Google Maps pharmacy search queries for every US county-equivalent
across all 50 states — saved STATE BY STATE (not one giant file).

Data source: US Census / FIPS county master list (bundled under data/).
Legal designations are preserved from the source data:
  - County  (most states)
  - Parish  (Louisiana)
  - Borough / Census Area / City and Borough  (Alaska)
  - Independent cities  (Virginia, and similar census "city" entries)

Outputs (per state):
  usa_pharmacy_queries_by_state/   pending states to scrape
  usa_pharmacy_queries_done/       already-scraped states (AL, AR, ...)
  usa_pharmacy_counts_by_state.csv overall state-wise summary (status=done|pending)

Example query formats:
  pharmacies in Benton County, AR
  pharmacies in Autauga County, AL
  pharmacies in Acadia Parish, LA
  pharmacies in Denali Borough, AK
"""

from __future__ import annotations

import csv
import re
import shutil
import sys
from collections import OrderedDict, defaultdict
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
DATA_CSV = ROOT / "data" / "state_and_county_fips_master.csv"
ZIP_OVERLAY_DIR = ROOT / "data" / "zip_overlays"
OUT_DIR = ROOT / "usa_pharmacy_queries_by_state"  # pending states only
DONE_DIR = ROOT / "usa_pharmacy_queries_done"  # already-scraped states
STATE_COUNTS_OUT = ROOT / "usa_pharmacy_counts_by_state.csv"
# Legacy single-file output (removed on each run)
LEGACY_ALL_IN_ONE = ROOT / "usa_pharmacy_queries.txt"
LEGACY_COUNTY_INDEX = ROOT / "usa_pharmacy_county_index.csv"

# Official 50 states only (exclude DC and territories)
US_STATES: OrderedDict[str, str] = OrderedDict(
    [
        ("AL", "Alabama"),
        ("AK", "Alaska"),
        ("AZ", "Arizona"),
        ("AR", "Arkansas"),
        ("CA", "California"),
        ("CO", "Colorado"),
        ("CT", "Connecticut"),
        ("DE", "Delaware"),
        ("FL", "Florida"),
        ("GA", "Georgia"),
        ("HI", "Hawaii"),
        ("ID", "Idaho"),
        ("IL", "Illinois"),
        ("IN", "Indiana"),
        ("IA", "Iowa"),
        ("KS", "Kansas"),
        ("KY", "Kentucky"),
        ("LA", "Louisiana"),
        ("ME", "Maine"),
        ("MD", "Maryland"),
        ("MA", "Massachusetts"),
        ("MI", "Michigan"),
        ("MN", "Minnesota"),
        ("MS", "Mississippi"),
        ("MO", "Missouri"),
        ("MT", "Montana"),
        ("NE", "Nebraska"),
        ("NV", "Nevada"),
        ("NH", "New Hampshire"),
        ("NJ", "New Jersey"),
        ("NM", "New Mexico"),
        ("NY", "New York"),
        ("NC", "North Carolina"),
        ("ND", "North Dakota"),
        ("OH", "Ohio"),
        ("OK", "Oklahoma"),
        ("OR", "Oregon"),
        ("PA", "Pennsylvania"),
        ("RI", "Rhode Island"),
        ("SC", "South Carolina"),
        ("SD", "South Dakota"),
        ("TN", "Tennessee"),
        ("TX", "Texas"),
        ("UT", "Utah"),
        ("VT", "Vermont"),
        ("VA", "Virginia"),
        ("WA", "Washington"),
        ("WV", "West Virginia"),
        ("WI", "Wisconsin"),
        ("WY", "Wyoming"),
    ]
)

# Primary + secondary terms: Maps often returns different result sets.
# Place-ID dedupe in postprocess_pharmacies.py collapses overlaps.
SEARCH_TERMS: tuple[str, ...] = (
    "pharmacies",
    "drug store",
)

# States already scraped with good coverage — pending folder skips these.
# Query files are still written under usa_pharmacy_queries_done/ for reference.
# AK/CO/CT/DE need ZIP re-scrape (county-only was too thin) — not listed here.
SKIP_STATES: set[str] = {
    "AL",  # Alabama  — already scraped (full counties)
    "AR",  # Arkansas — already scraped (full counties)
    "AZ",  # Arizona  — ZIP micro-targeted scrape done (~2152 raw)
}



def slug_state_name(state_name: str) -> str:
    """Safe filename fragment from state name."""
    return re.sub(r"[^A-Za-z0-9]+", "_", state_name).strip("_")


def state_basename(abbr: str, state_name: str) -> str:
    """e.g. AL_Alabama"""
    return f"{abbr}_{slug_state_name(state_name)}"


def classify_designation(place_name: str) -> str:
    """Return the legal / census designation type for reporting."""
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


def normalize_place_name(place_name: str) -> str:
    """
    Keep County / Parish / Borough / Census Area wording intact.
    Title-case Virginia-style independent 'city' suffix for cleaner queries.
    """
    name = place_name.strip()
    if name.endswith(" city") and not name.endswith("City and Borough"):
        name = name[: -len(" city")] + " City"
    return name


def build_query(place_name: str, state_abbr: str, term: str = "pharmacies") -> str:
    """
    Build one Google Maps search line.

    Place names from FIPS already include the correct suffix
    (County, Parish, Borough, Census Area, City, ...), so we do NOT
    append an extra 'County'.
    """
    return f"{term} in {normalize_place_name(place_name)}, {state_abbr}"


def expand_terms(location_queries: list[str]) -> list[str]:
    """
    For each 'pharmacies in LOC, ST' style line, emit all SEARCH_TERMS.
    Lines that are already non-pharmacies terms are kept as-is once.
    """
    out: list[str] = []
    seen: set[str] = set()
    for q in location_queries:
        q = q.strip()
        if not q:
            continue
        # Replace leading business term with each SEARCH_TERM
        m = re.match(r"^(pharmacies|pharmacy|drug store|drugstore)\s+in\s+(.+)$", q, re.I)
        if m:
            loc = m.group(2).strip()
            for term in SEARCH_TERMS:
                line = f"{term} in {loc}"
                if line not in seen:
                    seen.add(line)
                    out.append(line)
        else:
            if q not in seen:
                seen.add(q)
                out.append(q)
    return out


def load_localities(csv_path: Path) -> list[tuple[str, str, str]]:
    """Load (fips, name, state) rows for the 50 states."""
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Missing county data file: {csv_path}\n"
            "Expected data/state_and_county_fips_master.csv"
        )

    localities: list[tuple[str, str, str]] = []
    with csv_path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames:
            reader.fieldnames = [f.strip() for f in reader.fieldnames]

        for row in reader:
            fips = (row.get("fips") or "").strip()
            name = (row.get("name") or "").strip()
            state = (row.get("state") or "").strip().upper()

            if not fips or not name or state not in US_STATES:
                continue
            if fips.endswith("000"):
                continue

            localities.append((fips, name, state))

    return localities


def load_zip_overlay(abbr: str) -> tuple[set[str], list[str]]:
    """
    Optional per-state ZIP micro-targeting overlays.

    Files (under data/zip_overlays/):
      {ST}_exclude_counties.txt  — county names to skip (one per line),
                                   e.g. "Maricopa County" for dense ZIP coverage
      {ST}_zips.txt              — 5-digit ZIPs (one per line)
      {ST}_full_queries.txt      — if present, replaces the entire state query list

    Returns (exclude_county_names_lower, zip_codes).
    """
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


def write_state_files(
    out_dir: Path,
    abbr: str,
    state_name: str,
    rows: list[dict[str, str]],
) -> tuple[Path, Path, int, int, int]:
    """
    Write one queries .txt and one county-index .csv for a single state.

    Applies optional ZIP overlays for high-density counties (bypasses Maps
    ~120-result scroll cap by searching ZIP codes instead of whole county).
    Expands each location with SEARCH_TERMS (pharmacies + drug store).

    Returns (queries_path, counties_path, county_count, zip_count, query_count).
    """
    base = state_basename(abbr, state_name)
    queries_path = out_dir / f"{base}.txt"
    counties_path = out_dir / f"{base}_counties.csv"

    # Hand-crafted full query list wins (e.g. curated AZ county+ZIP list)
    full_override = ZIP_OVERLAY_DIR / f"{abbr}_full_queries.txt"
    if full_override.exists():
        base_queries = [
            ln.strip()
            for ln in full_override.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        queries = expand_terms(base_queries)
        queries_path.write_text("\n".join(queries) + ("\n" if queries else ""), encoding="utf-8")
        # Still write county index from FIPS rows (minus excludes) for bookkeeping
        exclude, zips = load_zip_overlay(abbr)
        rows_filtered = [
            r for r in rows if r["locality_name"].lower() not in exclude
        ]
        rows_sorted = sorted(rows_filtered, key=lambda r: r["locality_name"].lower())
        with counties_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(
                fh,
                fieldnames=[
                    "locality_index",
                    "state_abbr",
                    "state_name",
                    "locality_name",
                    "designation",
                    "fips",
                    "query",
                    "county_record_count",
                ],
            )
            writer.writeheader()
            for i, rec in enumerate(rows_sorted, start=1):
                writer.writerow(
                    {
                        "locality_index": i,
                        "state_abbr": rec["state_abbr"],
                        "state_name": rec["state_name"],
                        "locality_name": rec["locality_name"],
                        "designation": rec["designation"],
                        "fips": rec["fips"],
                        "query": rec["query"],
                        "county_record_count": 1,
                    }
                )
        return queries_path, counties_path, len(rows_sorted), len(zips), len(queries)

    exclude, zips = load_zip_overlay(abbr)
    rows_filtered = [r for r in rows if r["locality_name"].lower() not in exclude]
    rows_sorted = sorted(rows_filtered, key=lambda r: r["locality_name"].lower())

    location_queries: list[str] = [rec["query"] for rec in rows_sorted]
    for z in zips:
        location_queries.append(f"pharmacies in {z}, {abbr}")

    queries = expand_terms(location_queries)

    with queries_path.open("w", encoding="utf-8", newline="\n") as fh:
        for q in queries:
            fh.write(q + "\n")

    with counties_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "locality_index",
                "state_abbr",
                "state_name",
                "locality_name",
                "designation",
                "fips",
                "query",
                "county_record_count",
            ],
        )
        writer.writeheader()
        for i, rec in enumerate(rows_sorted, start=1):
            writer.writerow(
                {
                    "locality_index": i,
                    "state_abbr": rec["state_abbr"],
                    "state_name": rec["state_name"],
                    "locality_name": rec["locality_name"],
                    "designation": rec["designation"],
                    "fips": rec["fips"],
                    "query": rec["query"],
                    "county_record_count": 1,
                }
            )

    return queries_path, counties_path, len(rows_sorted), len(zips), len(queries)


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Generate USA pharmacy Maps queries by state")
    parser.add_argument(
        "--only",
        default="",
        help="Comma-separated state abbrs to rewrite only (e.g. AK,CO,CT,DE)",
    )
    parser.add_argument(
        "--keep-existing",
        action="store_true",
        help="Do not wipe pending/done folders (safe while another scrape is running)",
    )
    args = parser.parse_args()
    only = {s.strip().upper() for s in args.only.split(",") if s.strip()}

    localities = load_localities(DATA_CSV)

    seen: set[tuple[str, str]] = set()
    records: list[dict[str, str]] = []

    for fips, name, state in localities:
        display_name = normalize_place_name(name)
        key = (state, display_name.lower())
        if key in seen:
            continue
        seen.add(key)

        records.append(
            {
                "fips": fips,
                "state_abbr": state,
                "state_name": US_STATES[state],
                "locality_name": display_name,
                "designation": classify_designation(name),
                "query": build_query(name, state),
            }
        )

    by_state: dict[str, list[dict[str, str]]] = defaultdict(list)
    for rec in records:
        by_state[rec["state_abbr"]].append(rec)

    designation_totals: dict[str, int] = defaultdict(int)
    for rec in records:
        designation_totals[rec["designation"]] += 1

    # Fresh output folders each run (unless keeping existing / partial rewrite)
    if not args.keep_existing and not only:
        for folder in (OUT_DIR, DONE_DIR):
            if folder.exists():
                shutil.rmtree(folder)
            folder.mkdir(parents=True, exist_ok=True)
    else:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        DONE_DIR.mkdir(parents=True, exist_ok=True)

    # Remove legacy all-in-one files so data is only state-by-state
    for legacy in (LEGACY_ALL_IN_ONE, LEGACY_COUNTY_INDEX):
        if legacy.exists():
            legacy.unlink()

    pending_files: list[tuple[str, int, Path, Path]] = []
    done_files: list[tuple[str, int, Path, Path]] = []

    print("=" * 72)
    print("USA Pharmacy Query Generator — STATE BY STATE")
    print("=" * 72)
    print()
    print("Reference formats:")
    print("  pharmacies in Benton County, AR")
    print("  pharmacies in Autauga County, AL")
    print(f"  Search terms: {', '.join(SEARCH_TERMS)}")
    print()
    print(f"Already scraped (skip): {', '.join(sorted(SKIP_STATES)) or '(none)'}")
    print(f"Pending folder:  {OUT_DIR}")
    print(f"Done folder:     {DONE_DIR}")
    if only:
        print(f"Only rewriting:  {', '.join(sorted(only))}")
    if args.keep_existing:
        print("Mode:            keep-existing (no folder wipe)")
    print()

    print("DONE (already scraped — do not re-scrape):")
    for abbr, state_name in US_STATES.items():
        if abbr not in SKIP_STATES:
            continue
        if only and abbr not in only:
            continue
        rows = by_state.get(abbr, [])
        q_path, c_path, n_counties, n_zips, n_queries = write_state_files(
            DONE_DIR, abbr, state_name, rows
        )
        done_files.append((abbr, len(rows), q_path, c_path))
        extra = f" +{n_zips} ZIPs" if n_zips else ""
        print(
            f"  [{abbr}] {state_name:<16} {n_counties:4d} counties{extra} "
            f"-> {n_queries:4d} queries -> done/{q_path.name}"
        )

    print()
    print("PENDING (ready to scrape):")
    for abbr, state_name in US_STATES.items():
        if abbr in SKIP_STATES:
            continue
        if only and abbr not in only:
            continue
        rows = by_state.get(abbr, [])
        q_path, c_path, n_counties, n_zips, n_queries = write_state_files(
            OUT_DIR, abbr, state_name, rows
        )
        pending_files.append((abbr, len(rows), q_path, c_path))
        extra = f" +{n_zips} ZIPs" if n_zips else ""
        print(
            f"  [{abbr}] {state_name:<16} {n_counties:4d} counties{extra} "
            f"-> {n_queries:4d} queries -> {q_path.name}"
        )

    # --- Overall state-wise summary CSV ---
    with STATE_COUNTS_OUT.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "state_abbr",
                "state_name",
                "status",
                "locality_count",
                "county_count",
                "parish_count",
                "borough_count",
                "census_area_count",
                "independent_city_count",
                "other_count",
                "queries_file",
                "counties_file",
            ],
        )
        writer.writeheader()

        for abbr, state_name in US_STATES.items():
            rows = by_state.get(abbr, [])
            counts: dict[str, int] = defaultdict(int)
            for r in rows:
                counts[r["designation"]] += 1

            base = state_basename(abbr, state_name)
            is_done = abbr in SKIP_STATES
            folder = "usa_pharmacy_queries_done" if is_done else "usa_pharmacy_queries_by_state"
            writer.writerow(
                {
                    "state_abbr": abbr,
                    "state_name": state_name,
                    "status": "done" if is_done else "pending",
                    "locality_count": len(rows),
                    "county_count": counts["County"],
                    "parish_count": counts["Parish"],
                    "borough_count": counts["Borough"] + counts["City and Borough"],
                    "census_area_count": counts["Census Area"],
                    "independent_city_count": counts["Independent City"],
                    "other_count": counts["Other"] + counts["Municipality"],
                    "queries_file": f"{folder}/{base}.txt",
                    "counties_file": f"{folder}/{base}_counties.csv",
                }
            )

    total = len(records)
    pending_total = sum(n for _, n, _, _ in pending_files)
    done_total = sum(n for _, n, _, _ in done_files)
    generated_set = {r["query"] for r in records}

    print()
    print("Sample generated lines:")
    samples = [
        "pharmacies in Benton County, AR",
        "pharmacies in Autauga County, AL",
        "pharmacies in Acadia Parish, LA",
        "pharmacies in Denali Borough, AK",
        "pharmacies in Alexandria City, VA",
    ]
    for s in samples:
        mark = "OK" if s in generated_set else "MISSING"
        print(f"  [{mark}] {s}")

    print()
    print(f"States covered:              {len(US_STATES)}")
    print(f"Already done (skip scrape):  {len(done_files)} states / {done_total} localities")
    print(f"Pending to scrape:           {len(pending_files)} states / {pending_total} localities")
    print(f"Total localities:            {total}")
    print()
    print("Designation totals:")
    for key in (
        "County",
        "Parish",
        "Borough",
        "City and Borough",
        "Census Area",
        "Independent City",
        "Municipality",
        "Other",
    ):
        if designation_totals[key]:
            print(f"  {key:20s} {designation_totals[key]:5d}")

    print()
    print("Wrote:")
    print(f"  {OUT_DIR}   ({len(pending_files)} pending states)")
    print(f"  {DONE_DIR}  ({len(done_files)} done states)")
    print(f"  {STATE_COUNTS_OUT}")
    print("=" * 72)

    missing_states = [a for a in US_STATES if a not in by_state]
    if missing_states:
        print("WARNING: no localities for:", ", ".join(missing_states), file=sys.stderr)
        return 1

    for required in (
        "pharmacies in Benton County, AR",
        "pharmacies in Autauga County, AL",
    ):
        if required not in generated_set:
            print(f"ERROR: missing required example: {required}", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
