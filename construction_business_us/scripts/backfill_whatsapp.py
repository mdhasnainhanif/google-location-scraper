#!/usr/bin/env python3
"""Re-scan website → Facebook → Instagram for WhatsApp (Playwright, 10 processes)."""

from __future__ import annotations

import argparse
import csv
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def _shard(rows: list[dict[str, str]], worker_id: int, workers: int) -> list[dict[str, str]]:
    return [r for i, r in enumerate(rows) if i % workers == worker_id]


def _process_shard(
    worker_id: int,
    workers: int,
    rows: list[dict[str, str]],
    timeout_ms: int,
    phone_fallback: bool,
) -> list[tuple[int, str, str, bool]]:
    """Returns (global_index, business_name, wa, used_phone_fallback)."""
    from playwright.sync_api import sync_playwright

    from construction_business_us.whatsapp_browser import scan_whatsapp_playwright, whatsapp_from_phone_column

    out: list[tuple[int, str, str, bool]] = []
    shard = _shard(rows, worker_id, workers)
    indices = [i for i in range(len(rows)) if i % workers == worker_id]

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        for idx, row in zip(indices, shard):
            name = (row.get("Business Name") or "").strip()
            wa = scan_whatsapp_playwright(
                page,
                row.get("Website", ""),
                row.get("Facebook URL", ""),
                row.get("Instagram URL", ""),
                timeout_ms=timeout_ms,
            )
            used_fb = False
            if not wa and phone_fallback:
                wa = whatsapp_from_phone_column(row.get("Phone Number", ""))
                used_fb = bool(wa)
            out.append((idx, name, wa, used_fb))
        browser.close()
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill WhatsApp on texas_leads.csv")
    parser.add_argument("--workers", type=int, default=10, help="Parallel browser processes")
    parser.add_argument("--timeout-ms", type=int, default=20000, help="Page load timeout")
    parser.add_argument(
        "--phone-fallback",
        action="store_true",
        help="If no wa.me on site/social, use Phone Number column as WhatsApp dial",
    )
    args = parser.parse_args()

    from construction_business_us.export import rewrite_xlsx_from_csv
    from construction_business_us.settings import OUTPUT_COLUMNS, load_settings

    settings = load_settings()
    csv_path = settings.output_csv
    with open(csv_path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    workers = max(1, min(args.workers, len(rows) or 1))
    results: dict[int, tuple[str, bool]] = {}

    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(_process_shard, wid, workers, rows, args.timeout_ms, args.phone_fallback)
            for wid in range(workers)
        ]
        for fut in as_completed(futures):
            for idx, name, wa, used_fb in fut.result():
                results[idx] = (wa, used_fb)
                tag = "phone-fallback" if used_fb else ("OK" if wa else "--")
                print(f"[{tag}] {name}: {wa or 'not found'}")

    explicit = 0
    fallback = 0
    for i, row in enumerate(rows):
        wa, used_fb = results.get(i, ("", False))
        if wa:
            row["WhatsApp Number"] = wa
            if used_fb:
                fallback += 1
            else:
                explicit += 1

    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    rewrite_xlsx_from_csv(csv_path, settings.output_xlsx)
    filled = sum(1 for r in rows if (r.get("WhatsApp Number") or "").strip())
    print(
        f"Done: {filled}/{len(rows)} with WhatsApp "
        f"(explicit wa.me/social: {explicit}, phone fallback: {fallback})"
    )


if __name__ == "__main__":
    main()
