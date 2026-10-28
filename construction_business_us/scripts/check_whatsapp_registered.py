#!/usr/bin/env python3
"""
Verify if US numbers are registered on WhatsApp.

wa.me / api.whatsapp.com landing pages do NOT validate registration (always show
"Chat on WhatsApp"). Real check requires WhatsApp Web with a linked session (QR once).
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from construction_business_us.dedupe import normalize_phone
from construction_business_us.export import rewrite_xlsx_from_csv
from construction_business_us.settings import OUTPUT_COLUMNS, load_settings

PROFILE_DIR = REPO / "output" / "construction_business_us" / "wa_check_browser_profile"
RESULT_CSV = REPO / "output" / "construction_business_us" / "whatsapp_registered_check.csv"

NOT_ON_WA_MARKERS = (
    "isn't on whatsapp",
    "is not on whatsapp",
    "not on whatsapp",
    "couldn't find user",
    "could not find user",
    "phone number shared via url is invalid",
    "is not a valid phone number",
    "invalid phone number",
    "unable to find",
)

INVALID_POPUP_MARKERS = (
    "phone number shared via url is invalid",
    "isn't on whatsapp",
)


def _digits_e164_us(e164: str) -> str:
    d = normalize_phone(e164)
    return d.lstrip("+") if d.startswith("+") else d


def _logged_in(page) -> bool:
    try:
        body = page.inner_text("body").lower()
        if "scan" in body and "qr" in body:
            return False
        if "link with phone number" in body and "scan the qr" in body:
            return False
    except Exception:
        body = ""
    try:
        if page.locator("#pane-side").is_visible(timeout=2500):
            return True
        if page.locator('[data-testid="chat-list"]').is_visible(timeout=2500):
            return True
    except Exception:
        pass
    return False


def _wait_logged_in(page, wait_sec: float = 45) -> bool:
    deadline = time.monotonic() + wait_sec
    while time.monotonic() < deadline:
        if _logged_in(page):
            return True
        time.sleep(2)
    return False


def login_whatsapp(headless: bool = False, wait_sec: int = 300) -> None:
    from playwright.sync_api import sync_playwright

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    print("Opening WhatsApp Web - scan QR on phone: Linked devices -> Link a device")
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(PROFILE_DIR),
            headless=headless,
            channel="chrome",
            viewport={"width": 1280, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=120000)
        deadline = time.monotonic() + wait_sec
        while time.monotonic() < deadline:
            if _logged_in(page):
                print("Linked successfully. You can close the window.")
                ctx.close()
                return
            time.sleep(2)
        ctx.close()
        raise SystemExit("Login timeout — run again and scan QR within 5 minutes.")


def check_number_on_whatsapp_web(page, e164: str, timeout_ms: int = 60000) -> str:
    from construction_business_us.whatsapp_web_check import check_on_whatsapp_web

    return check_on_whatsapp_web(page, e164, timeout_ms=timeout_ms)


def run_checks(
    rows: list[dict[str, str]], headless: bool, delay_sec: float
) -> list[tuple[str, str, str]]:
    from playwright.sync_api import sync_playwright

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    results: list[tuple[str, str, str]] = []

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(PROFILE_DIR),
            headless=headless,
            channel="chrome",
            viewport={"width": 1280, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=120000)
        from construction_business_us.whatsapp_web_check import wait_whatsapp_ready

        if not _wait_logged_in(page, wait_sec=60):
            ctx.close()
            raise SystemExit(
                "WhatsApp Web not linked. Run first:\n"
                "  python construction_business_us/scripts/check_whatsapp_registered.py --login"
            )
        print("Waiting for WhatsApp sync (do not close browser)...")
        if not wait_whatsapp_ready(page, max_sec=360):
            ctx.close()
            raise SystemExit("WhatsApp sync timeout — keep browser open and retry.")

        for row in rows:
            name = (row.get("Business Name") or "").strip()
            wa = normalize_phone(row.get("WhatsApp Number") or row.get("Phone Number") or "")
            st = check_number_on_whatsapp_web(page, wa) if wa else "unknown"
            results.append((name, wa, st))
            print(f"{st:7}  {name}  {wa}")
            time.sleep(delay_sec)
        ctx.close()
    return results


def run_checks_unique_numbers(
    numbers: list[tuple[str, str]],
    headless: bool,
    delay_sec: float,
) -> dict[str, str]:
    """Check each unique E.164 once. numbers: list of (display_label, e164)."""
    from playwright.sync_api import sync_playwright

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    status_by_number: dict[str, str] = {}
    seen: set[str] = set()
    todo: list[tuple[str, str]] = []
    for label, e164 in numbers:
        if not e164 or e164 in seen:
            continue
        seen.add(e164)
        todo.append((label, e164))

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(PROFILE_DIR),
            headless=headless,
            channel="chrome",
            viewport={"width": 1280, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=120000)
        from construction_business_us.whatsapp_web_check import wait_whatsapp_ready

        if not _wait_logged_in(page, wait_sec=60):
            ctx.close()
            raise SystemExit(
                "WhatsApp Web not linked. Run first:\n"
                "  python construction_business_us/scripts/check_whatsapp_registered.py --login"
            )
        print("Waiting for WhatsApp sync (do not close browser)...")
        if not wait_whatsapp_ready(page, max_sec=360):
            ctx.close()
            raise SystemExit("WhatsApp sync timeout — keep browser open and retry.")

        for label, e164 in todo:
            st = check_number_on_whatsapp_web(page, e164)
            status_by_number[e164] = st
            print(f"{st:7}  {label}  {e164}")
            time.sleep(delay_sec)
        ctx.close()
    return status_by_number


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify WhatsApp registration (WhatsApp Web session)")
    parser.add_argument("--login", action="store_true", help="Open browser to scan QR and link WhatsApp Web")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--config", type=Path, default=None, help="e.g. construction_business_us/config_illinois.yaml")
    parser.add_argument(
        "--check-phone-and-wa",
        action="store_true",
        help="Check Phone Number and WhatsApp Number columns (unique numbers once each)",
    )
    parser.add_argument("--write", action="store_true", help="Merge WhatsApp Registered into leads CSV")
    parser.add_argument("--headless", action="store_true", help="Headless check (after --login)")
    parser.add_argument("--delay", type=float, default=1.2, help="Seconds between checks")
    args = parser.parse_args()

    if args.login:
        login_whatsapp(headless=False)
        return

    settings = load_settings(args.config)
    result_csv = settings.output_dir / "whatsapp_registered_check.csv"
    with open(settings.output_csv, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    if args.limit:
        rows = rows[: args.limit]

    if args.check_phone_and_wa:
        number_jobs: list[tuple[str, str]] = []
        for row in rows:
            name = (row.get("Business Name") or "").strip()
            ph = normalize_phone(row.get("Phone Number") or "")
            wa = normalize_phone(row.get("WhatsApp Number") or "")
            if ph:
                number_jobs.append((f"{name} [Phone]", ph))
            if wa:
                number_jobs.append((f"{name} [WhatsApp col]", wa))
        status_by_number = run_checks_unique_numbers(
            number_jobs, headless=args.headless, delay_sec=args.delay
        )
        report_rows: list[list[str]] = []
        for row in rows:
            name = (row.get("Business Name") or "").strip()
            ph = normalize_phone(row.get("Phone Number") or "")
            wa = normalize_phone(row.get("WhatsApp Number") or "")
            ph_st = status_by_number.get(ph, "") if ph else "empty"
            wa_st = status_by_number.get(wa, "") if wa else "empty"
            report_rows.append([name, ph, ph_st, wa, wa_st])
        yes_ph = sum(1 for r in report_rows if r[2] == "yes")
        no_ph = sum(1 for r in report_rows if r[2] == "no")
        yes_wa = sum(1 for r in report_rows if r[4] == "yes")
        no_wa = sum(1 for r in report_rows if r[4] == "no")
        empty_wa = sum(1 for r in report_rows if r[4] == "empty")
        uniq_yes = sum(1 for s in status_by_number.values() if s == "yes")
        uniq_no = sum(1 for s in status_by_number.values() if s == "no")
        uniq_unk = sum(1 for s in status_by_number.values() if s == "unknown")
        print(
            f"\nLeads: {len(report_rows)} | Phone on WA: yes={yes_ph} no={no_ph} | "
            f"WhatsApp col: yes={yes_wa} no={no_wa} empty={empty_wa}"
        )
        print(
            f"Unique numbers checked: {len(status_by_number)} "
            f"(yes={uniq_yes} no={uniq_no} unknown={uniq_unk})"
        )
        with open(result_csv, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(
                [
                    "Business Name",
                    "Phone Number",
                    "Phone On WhatsApp",
                    "WhatsApp Number",
                    "WhatsApp Col On WhatsApp",
                    "Check Method",
                ]
            )
            for r in report_rows:
                w.writerow(r + ["whatsapp_web"])
        print(f"Report: {result_csv}")
        return

    results = run_checks(rows, headless=args.headless, delay_sec=args.delay)

    yes = sum(1 for _, _, s in results if s == "yes")
    no = sum(1 for _, _, s in results if s == "no")
    unk = sum(1 for _, _, s in results if s == "unknown")
    print(f"\nSummary: yes={yes} no={no} unknown={unk} (total {len(results)})")
    print("Note: wa.me-only checks are NOT reliable; this uses WhatsApp Web.")

    with open(result_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Business Name", "WhatsApp Number", "WhatsApp Registered", "Check Method"])
        for name, wa, st in results:
            w.writerow([name, wa, st, "whatsapp_web"])
    print(f"Report: {result_csv}")

    if args.write:
        by_name = {n: s for n, _, s in results}
        cols = list(OUTPUT_COLUMNS)
        if "WhatsApp Registered" not in cols:
            cols.append("WhatsApp Registered")
        all_rows = list(csv.DictReader(open(settings.output_csv, encoding="utf-8")))
        for row in all_rows:
            name = (row.get("Business Name") or "").strip()
            if name in by_name:
                row["WhatsApp Registered"] = by_name[name]
        try:
            with open(settings.output_csv, "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
                w.writeheader()
                w.writerows(all_rows)
            rewrite_xlsx_from_csv(settings.output_csv, settings.output_xlsx)
            print(f"Updated {settings.output_csv}")
        except PermissionError:
            print("Could not write texas_leads.csv (close Excel). Report CSV saved.")


if __name__ == "__main__":
    main()
