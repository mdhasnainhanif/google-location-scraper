"""Resume state: counties processed, dedupe keys, skip stats."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ProgressState:
    saved_leads: int = 0
    counties_pass1_done: list[str] = field(default_factory=list)
    counties_pass2_done: list[str] = field(default_factory=list)
    county_lead_counts: dict[str, int] = field(default_factory=dict)
    seen_phones: set[str] = field(default_factory=set)
    seen_domains: set[str] = field(default_factory=set)
    seen_name_addr: set[str] = field(default_factory=set)
    skip_reasons: dict[str, int] = field(default_factory=dict)

    def record_skip(self, reason: str) -> None:
        self.skip_reasons[reason] = self.skip_reasons.get(reason, 0) + 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "saved_leads": self.saved_leads,
            "counties_pass1_done": self.counties_pass1_done,
            "counties_pass2_done": self.counties_pass2_done,
            "county_lead_counts": self.county_lead_counts,
            "seen_phones": sorted(self.seen_phones),
            "seen_domains": sorted(self.seen_domains),
            "seen_name_addr": sorted(self.seen_name_addr),
            "skip_reasons": self.skip_reasons,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ProgressState:
        return cls(
            saved_leads=int(data.get("saved_leads") or 0),
            counties_pass1_done=list(data.get("counties_pass1_done") or []),
            counties_pass2_done=list(data.get("counties_pass2_done") or []),
            county_lead_counts=dict(data.get("county_lead_counts") or {}),
            seen_phones=set(data.get("seen_phones") or []),
            seen_domains=set(data.get("seen_domains") or []),
            seen_name_addr=set(data.get("seen_name_addr") or []),
            skip_reasons=dict(data.get("skip_reasons") or {}),
        )


def load_progress(path: Path) -> ProgressState:
    if not path.exists():
        return ProgressState()
    with open(path, encoding="utf-8") as f:
        return ProgressState.from_dict(json.load(f))


def save_progress(path: Path, state: ProgressState) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state.to_dict(), f, indent=2)
