#!/usr/bin/env python3
"""Batch-check Illinois CSV Phone + WhatsApp columns via WhatsApp Web (local session or :8765 server)."""

from __future__ import annotations

import argparse
import csv
import sys
import time
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from construction_business_us.dedupe import normalize_phone
from construction_business_us.settings import load_settings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=REPO / "construction_business_us/config_illinois.yaml")
    parser.add_argument(
        "--server",
        default="http://127.0.0.1:8765",
        help="wa_verify_server base URL (empty = use check_whatsapp_registered.py in-process)",
    )
    parser.add_argument("--delay", type=float, default=0.25)
    args = parser.parse_args()

    settings = load_settings(args.config)
    rows = list(csv.DictReader(open(settings.output_csv, encoding="utf-8")))
    unique: dict[str, str] = {}
    for row in rows:
        name = (row.get("Business Name") or "").strip()
        for col, tag in (("Phone Number", "Phone"), ("WhatsApp Number", "WA")):
            n = normalize_phone(row.get(col) or "")
            if n and n not in unique:
                unique[n] = f"{name} [{tag}]"

    print(f"Leads: {len(rows)} | Unique numbers to check: {len(unique)}")

    status: dict[str, str] = {}
    if args.server.strip():
        base = args.server.rstrip("/")
        try:
            httpx.get(f"{base}/health", timeout=3.0)
        except httpx.HTTPError:
            print(
                "Verify server not running. Start:\n"
                "  START_WHATSAPP_VERIFY_SERVER.bat\n"
                "Scan QR if needed, then re-run this script."
            )
            return 1
        for n, label in unique.items():
            try:
                r = httpx.get(f"{base}/check", params={"phone": n}, timeout=90.0)
                st = (r.text or "unknown").strip().lower()
            except httpx.HTTPError as e:
                st = f"error:{type(e).__name__}"
            if st not in ("yes", "no"):
                st = "unknown" if "error" not in st else st
            status[n] = st
            print(f"{st:7}  {label}  {n}")
            time.sleep(args.delay)
    else:
        import importlib.util

        mod_path = REPO / "construction_business_us" / "scripts" / "check_whatsapp_registered.py"
        spec = importlib.util.spec_from_file_location("check_whatsapp_registered", mod_path)
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader
        spec.loader.exec_module(mod)
        jobs = [(label, n) for n, label in unique.items()]
        status = mod.run_checks_unique_numbers(jobs, headless=False, delay_sec=args.delay)

    report = settings.output_dir / "whatsapp_registered_check.csv"
    report_rows: list[list[str]] = []
    for row in rows:
        name = (row.get("Business Name") or "").strip()
        ph = normalize_phone(row.get("Phone Number") or "")
        wa = normalize_phone(row.get("WhatsApp Number") or "")
        ph_st = status.get(ph, "") if ph else "empty"
        wa_st = status.get(wa, "") if wa else "empty"
        report_rows.append([name, ph, ph_st, wa, wa_st])

    yes_ph = sum(1 for r in report_rows if r[2] == "yes")
    no_ph = sum(1 for r in report_rows if r[2] == "no")
    yes_wa = sum(1 for r in report_rows if r[4] == "yes")
    no_wa = sum(1 for r in report_rows if r[4] == "no")
    empty_wa = sum(1 for r in report_rows if r[4] == "empty")
    uniq_yes = sum(1 for s in status.values() if s == "yes")
    uniq_no = sum(1 for s in status.values() if s == "no")

    with open(report, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "Business Name",
                "Phone Number",
                "Phone On WhatsApp",
                "WhatsApp Number",
                "WhatsApp Col On WhatsApp",
            ]
        )
        w.writerows(report_rows)

    print(f"\n=== SUMMARY ===")
    print(f"Phone column:  on WA = {yes_ph} | not on WA = {no_ph} | (of {len(report_rows)} leads)")
    print(f"WhatsApp col:  on WA = {yes_wa} | not on WA = {no_wa} | empty = {empty_wa}")
    print(f"Unique numbers: yes={uniq_yes} no={uniq_no} total={len(status)}")
    print(f"Report: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
