"""Verify US numbers are active on WhatsApp."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

from construction_business_us.dedupe import normalize_phone
from construction_business_us.file_lock import file_lock

logger = logging.getLogger("construction_business_us")


def _cache_path() -> Path:
    env = os.environ.get("CONSTRUCTION_WHATSAPP_CACHE", "").strip()
    if env:
        return Path(env)
    return (
        Path(__file__).resolve().parents[1]
        / "output"
        / "construction_illinois"
        / "whatsapp_verify_cache.json"
    )


def _verify_remote(e164: str) -> str | None:
    """Call host verify server when WHATSAPP_VERIFY_URL is set (Docker → Windows host)."""
    base = os.environ.get("WHATSAPP_VERIFY_URL", "").strip()
    if not base:
        return None
    try:
        import httpx

        url = base.rstrip("/")
        if not url.endswith("/check"):
            url = url + "/check"
        r = httpx.get(url, params={"phone": e164}, timeout=200.0)
        if r.status_code != 200:
            logger.warning("WhatsApp verify HTTP %s for %s", r.status_code, e164)
            return "unknown"
        return (r.text or "").strip().splitlines()[-1].lower()
    except Exception as e:
        logger.warning("WhatsApp verify host unreachable (%s): %s", e164, e)
        return "unknown"


def _verify_lock_path() -> Path:
    env = os.environ.get("CONSTRUCTION_WA_VERIFY_LOCK", "").strip()
    if env:
        return Path(env)
    return _cache_path().with_name("wa_verify.lock")


def _load_cache() -> dict[str, bool]:
    path = _cache_path()
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return {k: bool(v) for k, v in json.load(f).items()}
    except Exception:
        return {}


def _save_cache(cache: dict[str, bool]) -> None:
    path = _cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2)


def _cache_get(e164: str) -> bool | None:
    lock = _cache_path().with_suffix(".cache.lock")
    with file_lock(lock):
        return _load_cache().get(e164)


def _cache_set(e164: str, active: bool) -> None:
    lock = _cache_path().with_suffix(".cache.lock")
    with file_lock(lock):
        c = _load_cache()
        c[e164] = active
        _save_cache(c)


def is_whatsapp_active(
    page,
    e164: str,
    *,
    checker_url: str,
) -> bool:
    """True only when WhatsApp Web session confirms registration."""
    n = normalize_phone(e164)
    if not n.startswith("+1") or len(n) < 12:
        return False
    cached = _cache_get(n)
    if cached is not None:
        return cached

    line = _verify_remote(n)
    if line is None:
        script = Path(__file__).resolve().parent / "scripts" / "wa_verify_one.py"
        with file_lock(_verify_lock_path(), timeout_sec=600):
            proc = subprocess.run(
                [sys.executable, str(script), n],
                capture_output=True,
                text=True,
                timeout=180,
                cwd=str(Path(__file__).resolve().parents[1]),
            )
        line = (proc.stdout or "").strip().splitlines()[-1] if proc.stdout else ""
    if line == "yes":
        result = True
    elif line == "no":
        result = False
    elif line == "unlinked":
        logger.warning("WhatsApp Web not linked for verify (%s)", n)
        result = False
    else:
        logger.debug("WhatsApp verify inconclusive for %s (%s)", n, line or proc.stderr)
        result = False
    _cache_set(n, result)
    if os.environ.get("CONSTRUCTION_FAST_WA", "").strip().lower() not in ("1", "true", "yes"):
        time.sleep(0.15)
    return result


def find_verified_whatsapp(
    page,
    maps_phone: str,
    maps_text: str,
    website_url: str,
    website_html: str | None,
    facebook: str,
    instagram: str,
    timeout_sec: int,
    checker_url: str,
) -> str:
    from construction_business_us.whatsapp_candidates import gather_whatsapp_candidates

    for candidate in gather_whatsapp_candidates(
        maps_phone, maps_text, website_url, website_html, facebook, instagram, timeout_sec
    ):
        if is_whatsapp_active(page, candidate, checker_url=checker_url):
            logger.info("Verified WhatsApp: %s", candidate)
            return candidate
    return ""
