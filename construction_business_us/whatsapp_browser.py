"""Playwright-based WhatsApp discovery (website → Facebook → Instagram)."""

from __future__ import annotations

import logging
from typing import Optional
from urllib.parse import urljoin, urlparse

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeout

from construction_business_us.social import find_whatsapp_in_bio_text, normalize_whatsapp
from construction_business_us.website import normalize_website_url

logger = logging.getLogger("construction_business_us")

CONTACT_SUFFIXES = ("/contact", "/contact-us", "/contactus", "/about", "/about-us", "/get-in-touch")


def _is_fetchable_url(url: str) -> bool:
    try:
        p = urlparse(url)
        if p.scheme not in ("http", "https"):
            return False
        host = p.netloc or ""
        return 0 < len(host) <= 253 and " " not in host
    except Exception:
        return False


def _wa_from_page(page: Page) -> str:
    html = page.content()
    wa = find_whatsapp_in_bio_text(html)
    if wa:
        return wa
    try:
        hrefs: list[str] = page.evaluate(
            """() => Array.from(document.querySelectorAll('a[href], [data-href]'))
            .map(el => el.href || el.getAttribute('data-href') || '')
            .filter(Boolean)"""
        )
    except Exception:
        hrefs = []
    for h in hrefs:
        if "wa.me" in h.lower() or "whatsapp" in h.lower():
            wa = find_whatsapp_in_bio_text(h)
            if wa:
                return wa
    return ""


def _goto_scan(page: Page, url: str, timeout_ms: int) -> str:
    if not _is_fetchable_url(url):
        return ""
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    except PlaywrightTimeout:
        return ""
    except Exception as e:
        logger.debug("goto failed %s: %s", url, e)
        return ""
    return _wa_from_page(page)


def scan_whatsapp_playwright(
    page: Page,
    website_url: str,
    facebook: str,
    instagram: str,
    *,
    timeout_ms: int = 20000,
) -> str:
    site = normalize_website_url(website_url)
    if site:
        wa = _goto_scan(page, site, timeout_ms)
        if wa:
            return wa
        for suf in CONTACT_SUFFIXES:
            wa = _goto_scan(page, urljoin(site.rstrip("/") + "/", suf.lstrip("/")), timeout_ms)
            if wa:
                return wa

    fb = (facebook or "").strip()
    if fb:
        for u in (
            fb.replace("www.facebook.com", "m.facebook.com"),
            fb.replace("www.facebook.com", "mbasic.facebook.com"),
            fb,
        ):
            wa = _goto_scan(page, u, timeout_ms)
            if wa:
                return wa

    ig = (instagram or "").strip().rstrip("/")
    if ig:
        for u in (ig + "/", ig.replace("www.instagram.com", "m.instagram.com") + "/"):
            wa = _goto_scan(page, u, timeout_ms)
            if wa:
                return wa
    return ""


def whatsapp_from_phone_column(phone: str) -> str:
    """Last resort: business phone as WhatsApp dial number (US)."""
    return normalize_whatsapp(phone)
