"""Website validation and HTML fetching."""

from __future__ import annotations

import logging
import re
import time
from typing import Optional
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger("construction_business_us")

PARKED_PATTERNS = (
    "domain is for sale",
    "buy this domain",
    "parked free",
    "godaddy",
    "this domain has expired",
    "namecheap",
    "coming soon",
)


def _client(timeout: int) -> httpx.Client:
    return httpx.Client(
        follow_redirects=True,
        timeout=timeout,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml",
        },
        verify=True,
    )


def normalize_website_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    if not u.startswith("http"):
        u = "https://" + u
    return u


def validate_website(
    url: str, timeout_sec: int = 10, *, max_attempts: int = 2
) -> tuple[bool, str, Optional[str]]:
    """
    Returns (ok, reason, html).
    Retries once on timeout by default.
    """
    u = normalize_website_url(url)
    if not u:
        return False, "missing_website", None

    last_err = "unknown"
    attempts = max(1, max_attempts)
    for attempt in range(attempts):
        try:
            with _client(timeout_sec) as client:
                resp = client.get(u)
            if resp.status_code != 200:
                return False, f"website_http_{resp.status_code}", None
            html = resp.text or ""
            ok, reason = check_website_html(html)
            if not ok:
                return False, reason, None
            return True, "", html
        except httpx.TimeoutException:
            last_err = "website_timeout"
            if attempt + 1 < attempts:
                time.sleep(0.5)
                continue
        except httpx.HTTPError as e:
            last_err = f"website_error_{type(e).__name__}"
            break
    return False, last_err, None


def check_website_html(html: str) -> tuple[bool, str]:
    """Validate already-fetched homepage (avoids duplicate HTTP GET)."""
    low = (html or "").lower()
    if any(p in low for p in PARKED_PATTERNS) and "construction" not in low[:5000]:
        return False, "parked_or_for_sale_domain"
    return True, ""


def fetch_html(url: str, timeout_sec: int = 10, *, max_attempts: int = 2) -> Optional[str]:
    ok, _, html = validate_website(url, timeout_sec, max_attempts=max_attempts)
    return html if ok else None


def fetch_html_page(url: str, timeout_sec: int = 8) -> Optional[str]:
    """GET a page without full parked-domain checks (contact/about subpages)."""
    u = normalize_website_url(url)
    if not u:
        return None
    try:
        with _client(timeout_sec) as client:
            resp = client.get(u)
        if resp.status_code == 200:
            return resp.text or ""
    except httpx.HTTPError:
        return None
    return None


def extract_links_from_html(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    hrefs: list[str] = []
    for a in soup.find_all("a", href=True):
        hrefs.append(a["href"].strip())
    for script in soup.find_all("script", type="application/ld+json"):
        text = script.string or script.get_text() or ""
        hrefs.extend(re.findall(r"https?://[^\s\"'<>]+", text))
    for meta in soup.find_all("meta", content=True):
        hrefs.append(meta["content"].strip())
    # Resolve relative
    resolved: list[str] = []
    for h in hrefs:
        if not h or " " in h:
            continue
        if h.startswith("//"):
            resolved.append("https:" + h)
        elif h.startswith("/"):
            from urllib.parse import urljoin

            resolved.append(urljoin(base_url, h))
        elif h.startswith("http"):
            try:
                host = urlparse(h).netloc
                if host and len(host) <= 253:
                    resolved.append(h)
            except Exception:
                continue
        else:
            continue
    return resolved
