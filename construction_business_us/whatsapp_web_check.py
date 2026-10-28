"""WhatsApp Web session: real registered / not registered check."""

from __future__ import annotations

import logging
import os
import re
import time
from pathlib import Path


def _fast_verify() -> bool:
    return os.environ.get("CONSTRUCTION_FAST_WA", "").strip().lower() in ("1", "true", "yes")

logger = logging.getLogger("construction_business_us")

NOT_ON_WA_MARKERS = (
    "phone number shared via url is invalid",
    "isn't on whatsapp",
    "is not on whatsapp",
    "not on whatsapp",
    "couldn't find",
    "could not find",
    "invalid phone",
    "not a valid whatsapp user",
)

DEFAULT_PROFILE = (
    Path(__file__).resolve().parents[1]
    / "output"
    / "construction_business_us"
    / "wa_check_browser_profile"
)


def profile_dir() -> Path:
    env = os.environ.get("WHATSAPP_WEB_PROFILE_DIR", "").strip()
    return Path(env) if env else DEFAULT_PROFILE


def _body_text(page) -> str:
    try:
        return page.inner_text("body").lower()
    except Exception:
        return ""


def _logged_in(page) -> bool:
    body = _body_text(page)
    if "scan" in body and "qr" in body:
        return False
    try:
        if page.locator("#pane-side").is_visible(timeout=2500):
            return True
        if page.locator('[data-testid="chat-list"]').is_visible(timeout=2500):
            return True
    except Exception:
        pass
    return False


def wait_whatsapp_ready(page, max_sec: float = 360) -> bool:
    """Logged in and initial message sync finished."""
    deadline = time.monotonic() + max_sec
    while time.monotonic() < deadline:
        if not _logged_in(page):
            time.sleep(2)
            continue
        body = _body_text(page)
        if "messages are downloading" in body or (
            "downloading" in body and "don't close" in body
        ):
            time.sleep(4)
            continue
        return True
    return _logged_in(page)


def _digits_us(e164: str) -> str:
    digits = "".join(c for c in e164 if c.isdigit())
    if len(digits) == 10:
        digits = "1" + digits
    if len(digits) == 11 and digits.startswith("1"):
        return digits
    return ""


def _parse_result_from_page(page) -> str | None:
    body = _body_text(page)
    if any(m in body for m in NOT_ON_WA_MARKERS):
        return "no"
    try:
        for blob in page.locator('[role="dialog"]').all_inner_texts():
            low = blob.lower()
            if any(m in low for m in NOT_ON_WA_MARKERS):
                return "no"
    except Exception:
        pass
    if page.locator('[data-testid="conversation-header"]').count() > 0:
        if not any(m in body for m in NOT_ON_WA_MARKERS):
            return "yes"
    footer = page.locator("footer").first
    try:
        if footer.is_visible(timeout=500):
            if page.locator('[data-testid="conversation-compose-box-input"]').count() > 0:
                return "yes"
            if page.locator('div[contenteditable="true"][data-tab="10"]').count() > 0:
                return "yes"
    except Exception:
        pass
    if "type a message" in body and not any(m in body for m in NOT_ON_WA_MARKERS):
        return "yes"
    return None


def _open_send_url(page, digits: str, timeout_ms: int) -> None:
    url = f"https://web.whatsapp.com/send?phone={digits}"
    page.goto(url, wait_until="load", timeout=timeout_ms)


def _check_via_new_chat(page, digits: str) -> str | None:
    try:
        page.goto("https://web.whatsapp.com", wait_until="load", timeout=60000)
        page.wait_for_timeout(1500)
        for sel in (
            '[data-icon="new-chat-outline"]',
            'span[data-icon="new-chat-outline"]',
            'button[aria-label="New chat"]',
            '[title="New chat"]',
        ):
            loc = page.locator(sel).first
            if loc.count() > 0:
                try:
                    loc.click(timeout=3000)
                    break
                except Exception:
                    continue
        else:
            return None

        page.wait_for_timeout(800)
        query = digits if digits.startswith("1") else f"1{digits}"
        search = page.get_by_role("textbox").filter(has_text=re.compile(r"^$"))
        if search.count() == 0:
            search = page.locator('div[contenteditable="true"][data-tab="3"]').first
        if search.count() == 0:
            search = page.get_by_placeholder(re.compile("Search", re.I)).first
        search.click(timeout=3000)
        search.fill("")
        search.type(query[-10:], delay=40)
        page.wait_for_timeout(3500)

        body = _body_text(page)
        if any(m in body for m in NOT_ON_WA_MARKERS):
            return "no"
        tail = digits[-4:]
        compact = body.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
        if tail in compact and "search" in body:
            if "isn't on whatsapp" in body or "not on whatsapp" in body:
                return "no"
            items = page.locator('[role="listitem"], [data-testid="cell-frame-container"]')
            if items.count() > 0:
                return "yes"
        return None
    except Exception:
        return None


def check_on_whatsapp_web(page, e164: str, timeout_ms: int = 60000) -> str:
    """Returns yes | no | unknown (unknown = not logged in or inconclusive)."""
    digits = _digits_us(e164)
    if not digits:
        return "unknown"
    ready_sec = 8 if _fast_verify() else 120
    if not wait_whatsapp_ready(page, max_sec=ready_sec):
        return "unknown"

    cap_ms = 22000 if _fast_verify() else timeout_ms
    try:
        _open_send_url(page, digits, cap_ms)
    except Exception:
        pass

    loop_sec = 10 if _fast_verify() else min(timeout_ms / 1000, 25)
    pause = 0.45 if _fast_verify() else 1.5
    deadline = time.monotonic() + loop_sec
    parsed: str | None = None
    while time.monotonic() < deadline:
        parsed = _parse_result_from_page(page)
        if parsed in ("yes", "no"):
            return parsed
        if "send" in page.url.lower() or page.locator('[data-testid="conversation-header"]').count():
            parsed = _parse_result_from_page(page)
            if parsed:
                return parsed
        time.sleep(pause)

    if _fast_verify():
        return parsed or "no"
    alt = _check_via_new_chat(page, digits)
    if alt in ("yes", "no"):
        return alt
    return parsed or "unknown"


def is_active_on_whatsapp(e164: str) -> bool | None:
    """One check in a short-lived browser (caller should hold wa_verify.lock)."""
    from playwright.sync_api import sync_playwright

    prof = profile_dir()
    prof.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            try:
                ctx = pw.chromium.launch_persistent_context(
                    str(prof),
                    headless=False,
                    channel="chrome",
                    viewport={"width": 1280, "height": 900},
                    args=["--disable-blink-features=AutomationControlled"],
                )
            except Exception:
                ctx = pw.chromium.launch_persistent_context(
                    str(prof),
                    headless=False,
                    viewport={"width": 1280, "height": 900},
                )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=120000)
            if not wait_whatsapp_ready(page, max_sec=90):
                logger.warning(
                    "WhatsApp Web not linked — run: python construction_business_us/scripts/check_whatsapp_registered.py --login"
                )
                ctx.close()
                return None
            result = check_on_whatsapp_web(page, e164)
            ctx.close()
    except Exception as e:
        logger.warning("WhatsApp verify browser error: %s", e)
        return None
    if result == "yes":
        return True
    if result == "no":
        return False
    return None
