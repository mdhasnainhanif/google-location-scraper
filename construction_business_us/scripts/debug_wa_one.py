#!/usr/bin/env python3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from construction_business_us.scripts.check_whatsapp_registered import (
    PROFILE_DIR,
    _wait_logged_in,
    check_number_on_whatsapp_web,
)
from playwright.sync_api import sync_playwright

phone = sys.argv[1] if len(sys.argv) > 1 else "+19794225123"

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        str(PROFILE_DIR),
        headless=False,
        channel="chrome",
        viewport={"width": 1280, "height": 900},
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto("https://web.whatsapp.com", timeout=120000)
    print("logged in:", _wait_logged_in(page, 45))
    digits = phone.replace("+", "").replace(" ", "")
    url = f"https://web.whatsapp.com/send?phone={digits}"
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    for sec in [3, 6, 10]:
        page.wait_for_timeout(sec * 1000)
        print(f"after {sec}s url:", page.url)
        for sel in [
            'button:has-text("Continue to chat")',
            'a:has-text("Continue to chat")',
            '[data-testid="conversation-header"]',
        ]:
            print(f"  {sel} count:", page.locator(sel).count())
    st = check_number_on_whatsapp_web(page, phone)
    print("result:", st)
    body = page.inner_text("body")
    print("--- body snippet ---")
    print(body[:1200])
    page.screenshot(path=str(REPO / "output" / "construction_business_us" / "wa_debug.png"))
    ctx.close()
