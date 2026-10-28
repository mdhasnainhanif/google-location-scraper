#!/usr/bin/env python3
"""Build illinois_counties.json (all IL counties from Census FIPS geojson)."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT_JSON = Path(__file__).resolve().parents[1] / "data" / "illinois_counties.json"
CENSUS_GEOJSON = (
    "https://raw.githubusercontent.com/plotly/datasets/master/geojson-counties-fips.json"
)


def main() -> None:
    with urllib.request.urlopen(CENSUS_GEOJSON, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    counties: list[dict] = []
    for feat in data.get("features") or []:
        fips = str(feat.get("id") or "")
        if not fips.startswith("17"):
            continue
        props = feat.get("properties") or {}
        name = str(props.get("NAME") or "").replace(" County", "").strip()
        if not name:
            continue
        counties.append(
            {
                "name": name,
                "full_name": f"{name} County",
                "fips": fips,
                "state": "Illinois",
                "state_abbr": "IL",
                "population": 0,
            }
        )

    counties.sort(key=lambda c: c["name"])
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(counties, f, indent=2)
    print(f"Wrote {len(counties)} counties -> {OUT_JSON}")


if __name__ == "__main__":
    main()
