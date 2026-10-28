#!/usr/bin/env python3
"""Drop or fix leads with invalid Facebook/Instagram profile URLs."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from construction_business_us.export import rewrite_xlsx_from_csv
from construction_business_us.settings import OUTPUT_COLUMNS, load_settings
from construction_business_us.social import (
    enrich_social_from_maps_and_site,
    find_social_in_urls,
    normalize_facebook_url,
    normalize_instagram_url,
    validate_social_links,
)
from construction_business_us.website import fetch_html, normalize_website_url


def main() -> None:
    settings = load_settings()
    path = settings.output_csv
    kept: list[dict[str, str]] = []
    removed: list[str] = []
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        site = normalize_website_url(row.get("Website", ""))
        fb = row.get("Facebook URL", "")
        ig = row.get("Instagram URL", "")
        html = fetch_html(site, settings.website_timeout_sec) if site else None
        if html:
            wfb, wig = enrich_social_from_maps_and_site("", html, site)
            fb = wfb or fb
            ig = wig or ig
        fb = normalize_facebook_url(fb)
        ig = normalize_instagram_url(ig)
        ok, reason, fb, ig = validate_social_links(fb, ig)
        if not ok:
            removed.append(f"{row.get('Business Name')} ({reason})")
            continue
        row["Facebook URL"] = fb
        row["Instagram URL"] = ig
        kept.append(row)
        print(f"KEEP {row.get('Business Name')}")
    out = path
    try:
        f = open(path, "w", encoding="utf-8", newline="")
    except PermissionError:
        out = path.with_name("texas_leads_cleaned.csv")
        f = open(out, "w", encoding="utf-8", newline="")
        print(f"WARNING: Close Excel. Wrote to {out} instead.")
    with f:
        w = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(kept)
    if out == path:
        rewrite_xlsx_from_csv(path, settings.output_xlsx)
    print(f"Kept {len(kept)}, removed {len(removed)}")
    for r in removed:
        print(f"  REMOVED: {r}")


if __name__ == "__main__":
    main()
