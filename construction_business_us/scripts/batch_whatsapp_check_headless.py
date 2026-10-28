#!/usr/bin/env python3
"""Batch WhatsApp check (requires linked profile)."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from construction_business_us.whatsapp_web_check import (
    check_on_whatsapp_web,
    profile_dir,
    wait_whatsapp_ready,
)
from playwright.sync_api import sync_playwright


def main() -> None:
    csv_path = REPO / "output" / "construction_business_us" / "texas_leads.csv"
    limit = 8
    if len(sys.argv) > 1:
        limit = int(sys.argv[1])

    phones: list[tuple[str, str]] = []
    with open(csv_path, encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            wa = (row.get("WhatsApp Number") or row.get("Phone Number") or "").strip()
            if wa:
                phones.append((row.get("Business Name", "")[:40], wa))
            if len(phones) >= limit:
                break

    prof = profile_dir()
    print(f"Profile: {prof}")
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(prof),
            headless=False,
            channel="chrome",
            viewport={"width": 1280, "height": 900},
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://web.whatsapp.com", timeout=120000)
        ok = wait_whatsapp_ready(page, 120)
        print(f"Logged in: {ok}")
        if not ok:
            ctx.close()
            sys.exit(2)
        yes = no = unk = 0
        for name, num in phones:
            st = check_on_whatsapp_web(page, num)
            if st == "yes":
                yes += 1
            elif st == "no":
                no += 1
            else:
                unk += 1
            print(f"{st:7}  {num}  {name}")
        print(f"\nSummary: yes={yes} no={no} unknown={unk}")
        ctx.close()


if __name__ == "__main__":
    main()
