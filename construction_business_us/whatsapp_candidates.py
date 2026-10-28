"""Collect phone candidates for WhatsApp verification (site/social first, then Maps phone)."""

from __future__ import annotations

import re
from typing import Optional

from construction_business_us.dedupe import normalize_phone
from construction_business_us.social import find_whatsapp, find_whatsapp_in_bio_text, normalize_whatsapp
from construction_business_us.website import extract_links_from_html, fetch_html_page

TEL_RE = re.compile(r"tel:([+\d\s().-]{10,20})", re.I)
PHONEish_RE = re.compile(r"(\+1[\d\s().-]{10,18}|\(\d{3}\)\s*\d{3}[\s.-]?\d{4})")


def _add_unique(out: list[str], seen: set[str], raw: str) -> None:
    n = normalize_phone(raw)
    if len(n) >= 12 and n.startswith("+1") and n not in seen:
        seen.add(n)
        out.append(n)


def phones_from_html(html: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    if not html:
        return out
    wa = normalize_whatsapp(find_whatsapp(html) or find_whatsapp_in_bio_text(html))
    if wa:
        _add_unique(out, seen, wa)
    for m in TEL_RE.findall(html):
        _add_unique(out, seen, m)
    for m in PHONEish_RE.findall(html):
        _add_unique(out, seen, m)
    return out


def gather_whatsapp_candidates(
    maps_phone: str,
    maps_text: str,
    website_url: str,
    website_html: Optional[str],
    facebook: str,
    instagram: str,
    timeout_sec: int,
) -> list[str]:
    """Ordered unique E.164 candidates — explicit site/social WA links before Maps phone."""
    seen: set[str] = set()
    ordered: list[str] = []
    fetch_sec = min(max(timeout_sec, 3), 5)

    def add(raw: str) -> None:
        n = normalize_phone(raw)
        if n and n not in seen and len(n) >= 12:
            seen.add(n)
            ordered.append(n)

    if website_html:
        for p in phones_from_html(website_html):
            add(p)
    for p in phones_from_html(maps_text or ""):
        add(p)

    if website_url and website_html and len(ordered) < 6:
        links = extract_links_from_html(website_html, website_url)
        sub_fetched = 0
        for link in links[:25]:
            low = link.lower()
            if not any(x in low for x in ("contact", "about", "reach", "whatsapp")):
                continue
            sub = fetch_html_page(link, fetch_sec)
            for p in phones_from_html(sub or ""):
                add(p)
            sub_fetched += 1
            if sub_fetched >= 2 or len(ordered) >= 8:
                break

    from construction_business_us.social import _fetch_social_html

    if len(ordered) < 8:
        social_urls: list[str] = []
        if facebook:
            social_urls.append(facebook.replace("www.facebook.com", "m.facebook.com"))
        if instagram:
            social_urls.append(instagram.rstrip("/") + "/")
        for url in social_urls[:2]:
            html = _fetch_social_html(url, fetch_sec) or fetch_html_page(url, fetch_sec)
            for p in phones_from_html(html or ""):
                add(p)

    add(maps_phone)

    return ordered[:8]
