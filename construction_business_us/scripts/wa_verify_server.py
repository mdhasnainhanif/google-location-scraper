#!/usr/bin/env python3
"""
Project WhatsApp verify service: keeps Chrome + WhatsApp Web open on the host.
Docker Illinois workers call http://host.docker.internal:8765/check?phone=+1...
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
os.environ.setdefault("CONSTRUCTION_FAST_WA", "1")

from construction_business_us.dedupe import normalize_phone
from construction_business_us.whatsapp_web_check import (
    check_on_whatsapp_web,
    profile_dir,
    wait_whatsapp_ready,
)

_pw = None
_ctx = None
_page = None
_browser_lock = threading.Lock()


def _ensure_browser(*, login_wait_sec: int = 300) -> bool:
    global _pw, _ctx, _page
    if _page is not None:
        return True
    from playwright.sync_api import sync_playwright

    prof = profile_dir()
    prof.mkdir(parents=True, exist_ok=True)
    print(f"Opening WhatsApp Web in Chrome (profile: {prof})", flush=True)
    print("Scan QR on phone if asked: WhatsApp -> Linked devices -> Link a device", flush=True)
    _pw = sync_playwright().start()
    try:
        _ctx = _pw.chromium.launch_persistent_context(
            str(prof),
            headless=False,
            channel="chrome",
            viewport={"width": 1280, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
    except Exception:
        _ctx = _pw.chromium.launch_persistent_context(
            str(prof),
            headless=False,
            viewport={"width": 1280, "height": 900},
        )
    _page = _ctx.pages[0] if _ctx.pages else _ctx.new_page()
    _page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=120000)
    if not wait_whatsapp_ready(_page, max_sec=float(login_wait_sec)):
        print("ERROR: WhatsApp Web not linked. Run check_whatsapp_registered.py --login", flush=True)
        return False
    print("WhatsApp Web ready — verify API listening.", flush=True)
    return True


def verify_e164(e164: str) -> str:
    n = normalize_phone(e164)
    if not n.startswith("+1") or len(n) < 12:
        return "no"
    with _browser_lock:
        if _page is None:
            if not _ensure_browser():
                return "unlinked"
        elif not wait_whatsapp_ready(_page, max_sec=5):
            if not _ensure_browser():
                return "unlinked"
        result = check_on_whatsapp_web(_page, n)
    if result in ("yes", "no"):
        return result
    return "unknown"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path not in ("/check", "/health", "/"):
            self.send_error(404)
            return
        if parsed.path in ("/health", "/"):
            body = b"ok\n" if _page is not None else b"starting\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        qs = parse_qs(parsed.query)
        phone = (qs.get("phone") or [""])[0]
        status = verify_e164(phone)
        print(f"verify {phone} -> {status}", flush=True)
        body = (status + "\n").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    parser = argparse.ArgumentParser(description="WhatsApp Web verify server (host browser)")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--login-wait", type=int, default=300, help="Seconds to wait for QR login")
    args = parser.parse_args()

    def boot() -> None:
        ok = _ensure_browser(login_wait_sec=args.login_wait)
        if not ok:
            print("Browser login failed — scan QR in Chrome window and leave this running.", flush=True)

    threading.Thread(target=boot, daemon=True).start()

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Verify API: http://127.0.0.1:{args.port}/check?phone=+1XXXXXXXXXX", flush=True)
    print("Chrome opens for WhatsApp Web — leave this window open.", flush=True)
    try:
        server.serve_forever()
    finally:
        if _ctx:
            _ctx.close()
        if _pw:
            _pw.stop()


if __name__ == "__main__":
    main()
