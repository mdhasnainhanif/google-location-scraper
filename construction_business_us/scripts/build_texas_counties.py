#!/usr/bin/env python3
"""Build texas_counties.json from repo CSV + Census population estimates (2023)."""

from __future__ import annotations

import csv
import json
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC_CSV = REPO / "usa_pharmacy_queries_by_state" / "TX_Texas_counties.csv"
OUT_JSON = Path(__file__).resolve().parents[1] / "data" / "texas_counties.json"
CENSUS_GEOJSON = (
    "https://raw.githubusercontent.com/plotly/datasets/master/geojson-counties-fips.json"
)

# Census PEP 2023 county estimates (Texas FIPS 48xxx) — subset via API would be ideal;
# we merge names from CSV and fetch population from a bundled TSV when offline.
POPULATION_TSV_URL = (
    "https://raw.githubusercontent.com/OpenDataDE/State-zip-code-GeoJSON/"
    "master/data/county_population_2020.csv"
)


def load_population_by_fips() -> dict[str, int]:
    """Best-effort population map; returns empty dict if fetch fails."""
    try:
        with urllib.request.urlopen(POPULATION_TSV_URL, timeout=30) as resp:
            text = resp.read().decode("utf-8", errors="replace")
    except OSError:
        return {}

    pops: dict[str, int] = {}
    reader = csv.DictReader(text.splitlines())
    for row in reader:
        if row.get("state") == "48" or row.get("STATE") == "48":
            fips = row.get("county") or row.get("COUNTY") or ""
            pop = row.get("population") or row.get("POPULATION") or "0"
            if fips:
                pops[f"48{fips.zfill(3)}"] = int(float(pop))
    return pops


def load_texas_from_census_geojson() -> dict[str, dict]:
    """All 254 Texas counties from Census FIPS geojson."""
    out: dict[str, dict] = {}
    try:
        with urllib.request.urlopen(CENSUS_GEOJSON, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except OSError:
        return out
    for feat in data.get("features") or []:
        fips = str(feat.get("id") or "")
        if not fips.startswith("48"):
            continue
        props = feat.get("properties") or {}
        name = str(props.get("NAME") or "").replace(" County", "").strip()
        if not name:
            continue
        out[name] = {
            "name": name,
            "full_name": f"{name} County",
            "fips": fips,
            "state": "Texas",
            "state_abbr": "TX",
            "population": 0,
        }
    return out


def main() -> None:
    counties = load_texas_from_census_geojson()
    if not counties and SRC_CSV.exists():
        counties = {}
    with open(SRC_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = row["locality_name"].replace(" County", "").strip()
            fips = row.get("fips", "").strip()
            counties[name] = {
                "name": name,
                "full_name": row["locality_name"].strip(),
                "fips": fips or counties.get(name, {}).get("fips", ""),
                "state": "Texas",
                "state_abbr": "TX",
                "population": counties.get(name, {}).get("population", 0),
            }

    pops = load_population_by_fips()
    for c in counties.values():
        fips = c.get("fips") or ""
        if fips in pops:
            c["population"] = pops[fips]

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(counties.values(), key=lambda x: (-x["population"], x["name"]))
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(ordered, f, indent=2)
    print(f"Wrote {len(ordered)} counties to {OUT_JSON}")


if __name__ == "__main__":
    main()
