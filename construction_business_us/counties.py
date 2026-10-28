"""Load Texas counties from JSON dataset."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class County:
    name: str
    full_name: str
    fips: str
    state: str
    state_abbr: str
    population: int


def load_counties(path: Path) -> list[County]:
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    return [
        County(
            name=str(item["name"]),
            full_name=str(item.get("full_name") or f"{item['name']} County"),
            fips=str(item.get("fips") or ""),
            state=str(item.get("state") or "Texas"),
            state_abbr=str(item.get("state_abbr") or "TX"),
            population=int(item.get("population") or 0),
        )
        for item in raw
    ]
