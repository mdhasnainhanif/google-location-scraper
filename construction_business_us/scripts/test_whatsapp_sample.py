#!/usr/bin/env python3
"""Test WhatsApp registration for sample numbers (WhatsApp Web session required)."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from construction_business_us.whatsapp_web_check import check_on_whatsapp_web, profile_dir
from playwright.sync_api import sync_playwright


def main() -> None:
    samples = ["+19794225123", "+10000000000", "+13125551234"]
    if len(sys.argv) > 1:
        samples = sys.argv[1:]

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
        input("Scan QR if needed, then press Enter here...")
        for num in samples:
            st = check_on_whatsapp_web(page, num)
            print(f"{st:7}  {num}")
        ctx.close()


if __name__ == "__main__":
    main()
