"""Google Maps search and place detail extraction via Playwright."""

from __future__ import annotations

import logging
import random
import re
import time
from typing import Iterator
from urllib.parse import quote_plus

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeout

from construction_business_us.browser import detect_captcha_or_block, dismiss_consent_if_present, random_delay
from construction_business_us.filters import RawLead, parse_rating, parse_review_count
from construction_business_us.settings import Settings

logger = logging.getLogger("construction_business_us")


def build_search_query(keyword: str, county_full_name: str, state: str) -> str:
    return f"{keyword} in {county_full_name}, {state}"


def search_county(page: Page, query: str, settings: Settings) -> list[str]:
    """Run Maps search and return place detail URLs."""
    url = f"https://www.google.com/maps/search/{quote_plus(query)}"
    logger.info("Maps search: %s", query)
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=settings.maps_page_timeout_ms)
    except PlaywrightTimeout:
        logger.warning("Maps search timeout for %s", query)
        return []

    random_delay(settings)
    dismiss_consent_if_present(page)
    if detect_captcha_or_block(page):
        logger.error("CAPTCHA or block detected — pause and retry manually later")
        return []

    feed = page.locator('div[role="feed"]')
    try:
        feed.wait_for(state="visible", timeout=12000)
    except PlaywrightTimeout:
        logger.info("No results feed for %s", query)
        return []

    for _ in range(settings.maps_scroll_rounds):
        try:
            page.evaluate(
                """() => {
                const f = document.querySelector('div[role="feed"]');
                if (f) f.scrollTop = f.scrollHeight;
            }"""
            )
        except Exception:
            pass
        random_delay(settings)

    links: list[str] = []
    anchors = page.locator('a[href*="/maps/place/"]')
    count = min(anchors.count(), settings.max_results_per_county_search * 2)
    seen: set[str] = set()
    for i in range(count):
        try:
            href = anchors.nth(i).get_attribute("href") or ""
        except Exception:
            continue
        if "/maps/place/" not in href:
            continue
        if href in seen:
            continue
        seen.add(href)
        links.append(href)
        if len(links) >= settings.max_results_per_county_search:
            break
    return links


def extract_maps_data(page: Page, place_url: str, settings: Settings) -> RawLead | None:
    """Open place panel and parse fields."""
    try:
        page.goto(place_url, wait_until="domcontentloaded", timeout=settings.maps_page_timeout_ms)
    except PlaywrightTimeout:
        return None
    random_delay(settings)
    dismiss_consent_if_present(page)

    try:
        page.wait_for_selector("h1", timeout=4500)
    except PlaywrightTimeout:
        return None

    panel_text = ""
    try:
        panel_text = page.locator('[role="main"]').inner_text(timeout=8000)
    except Exception:
        try:
            panel_text = page.inner_text("body")
        except Exception:
            panel_text = ""

    name = ""
    try:
        name = page.locator("h1").first.inner_text(timeout=5000).strip()
    except Exception:
        return None

    category = ""
    try:
        category = page.locator('button[jsaction*="category"]').first.inner_text(timeout=3000).strip()
    except Exception:
        m = re.search(r"\n([^\n]+)\n", panel_text)
        category = m.group(1).strip() if m else ""

    address = ""
    try:
        addr_btn = page.locator('button[data-item-id="address"]').first
        address = addr_btn.get_attribute("aria-label") or addr_btn.inner_text(timeout=3000)
        address = address.replace("Address:", "").strip()
    except Exception:
        m = re.search(r"(\d+[^\n]+\d{5}[^\n]*)", panel_text)
        address = m.group(1).strip() if m else ""

    phone = ""
    try:
        ph = page.locator('button[data-item-id^="phone"]').first
        phone = ph.get_attribute("aria-label") or ph.inner_text(timeout=3000)
        phone = re.sub(r"^Phone:\s*", "", phone, flags=re.I).strip()
    except Exception:
        m = re.search(r"(\+1[\d\s\-().]{10,}|(\(\d{3}\)\s*\d{3}-\d{4}))", panel_text)
        phone = m.group(0).strip() if m else ""

    website = ""
    try:
        web = page.locator('a[data-item-id="authority"]').first
        website = web.get_attribute("href") or ""
    except Exception:
        pass

    status = ""
    if re.search(r"Permanently closed", panel_text, re.I):
        status = "Permanently closed"
    elif re.search(r"Temporarily closed", panel_text, re.I):
        status = "Temporarily closed"

    rating = parse_rating(panel_text)
    reviews = parse_review_count(panel_text)

    # Collect social URLs visible on Maps panel
    extra_urls = page.locator("a[href]").evaluate_all(
        "els => els.map(e => e.href).filter(h => h.includes('facebook') || h.includes('instagram'))"
    )
    maps_social_blob = panel_text + "\n" + "\n".join(extra_urls or [])

    return RawLead(
        name=name,
        category=category,
        address=address,
        phone=phone,
        website=website,
        rating=rating,
        review_count=reviews,
        maps_url=place_url.split("?")[0],
        status=status,
        maps_panel_text=maps_social_blob,
    )


def iter_keyword_queries(settings: Settings, county_full_name: str, state: str) -> Iterator[str]:
    kws = settings.search_keywords[:]
    random.shuffle(kws)
    for kw in kws:
        yield build_search_query(kw, county_full_name, state)
