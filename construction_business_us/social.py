"""Social link discovery, normalization, validation, WhatsApp extraction."""

from __future__ import annotations

import logging
import re
from typing import Optional
from urllib.parse import parse_qs, urlparse, urlunparse

import httpx

from construction_business_us.website import (
    extract_links_from_html,
    fetch_html_page,
    normalize_website_url,
)

logger = logging.getLogger("construction_business_us")

FB_HOSTS = ("facebook.com", "fb.com", "m.facebook.com")
IG_HOSTS = ("instagram.com", "www.instagram.com")

JUNK_FB_PATH = (
    "/sharer",
    "/share.php",
    "/share/",
    "/dialog/",
    "/login",
    "/facebook",
    "/pages/create",
    "/help/",
    "/policies/",
    "/l.php",
    "/watch/",
)
JUNK_IG_PATH = ("/accounts/", "/explore/", "/instagram", "/p/", "/reel/", "/stories/")

GENERIC_PROFILE_SLUGS = frozenset(
    {
        "squarespace",
        "wix",
        "wordpress",
        "facebook",
        "instagram",
        "meta",
        "yourbrand",
        "profile",
        "home",
        "pages",
        "share",
        "sharer",
        "profile.php",
    }
)

BUILDER_FB_SLUGS = frozenset({"wix", "squarespace", "wordpress", "godaddy", "weebly"})


def _strip_query(url: str) -> str:
    try:
        p = urlparse(url)
        return urlunparse((p.scheme, p.netloc, p.path.rstrip("/"), "", "", ""))
    except Exception:
        return url


def normalize_facebook_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    if u.startswith("//"):
        u = "https:" + u
    if not u.startswith("http"):
        u = "https://" + u
    low = u.lower()
    if not any(h in low for h in FB_HOSTS):
        return ""
    if "sharer.php" in low or "share?url=" in low or "/share/" in low:
        return ""
    p = urlparse(u)
    path = (p.path or "").lower()
    if any(j in path for j in JUNK_FB_PATH):
        return ""
    if path in ("", "/"):
        return ""
    # profile.php requires ?id=
    if "profile.php" in path:
        pid = (parse_qs(p.query).get("id") or [""])[0].strip()
        if not pid or not pid.isdigit():
            return ""
        return f"https://www.facebook.com/profile.php?id={pid}"
    parts = [x for x in path.split("/") if x]
    if not parts:
        return ""
    slug = parts[0].lower()
    if slug in GENERIC_PROFILE_SLUGS or slug in BUILDER_FB_SLUGS:
        return ""
    # pages/PageName/... or people/Name/id
    if slug == "pages" and len(parts) >= 2:
        page = parts[1].lower()
        if page in BUILDER_FB_SLUGS:
            return ""
        return f"https://www.facebook.com/{parts[0]}/{parts[1]}"
    if slug.isdigit():
        return f"https://www.facebook.com/{slug}"
    if re.fullmatch(r"[a-z0-9.]{2,}", slug):
        return f"https://www.facebook.com/{slug}"
    return ""


def normalize_instagram_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    if u.startswith("//"):
        u = "https:" + u
    if not u.startswith("http"):
        u = "https://" + u
    low = u.lower()
    if "instagram.com" not in low:
        return ""
    p = urlparse(u)
    path = (p.path or "").lower()
    if any(j in path for j in JUNK_IG_PATH):
        return ""
    parts = [x for x in path.split("/") if x]
    if not parts:
        return ""
    if parts[0] in ("instagram", "www"):
        return ""
    handle = parts[0]
    if handle.lower() in GENERIC_PROFILE_SLUGS or handle.lower() in BUILDER_FB_SLUGS:
        return ""
    if not re.fullmatch(r"[a-z0-9._]{2,30}", handle, re.I):
        return ""
    return f"https://www.instagram.com/{handle.lower()}/"


def _facebook_quality(url: str) -> int:
    if not url:
        return -1
    if "profile.php?id=" in url:
        return 10
    p = urlparse(url)
    slug = (p.path or "").strip("/").split("/")[0]
    if slug.isdigit():
        return 8
    if slug == "pages":
        return 9
    return 7


def _instagram_quality(url: str) -> int:
    return 7 if url else -1


def find_social_in_urls(urls: list[str]) -> tuple[str, str]:
    fb_best = ("", -1)
    ig_best = ("", -1)
    for raw in urls:
        nfb = normalize_facebook_url(raw)
        nig = normalize_instagram_url(raw)
        if nfb:
            q = _facebook_quality(nfb)
            if q > fb_best[1]:
                fb_best = (nfb, q)
        if nig:
            q = _instagram_quality(nig)
            if q > ig_best[1]:
                ig_best = (nig, q)
    return fb_best[0], ig_best[0]


def find_social_links_from_maps_panel_text(text: str) -> tuple[str, str]:
    urls = re.findall(r"https?://[^\s\"'<>]+", text or "")
    return find_social_in_urls(urls)


def find_social_links_from_website(html: str, base_url: str) -> tuple[str, str]:
    links = extract_links_from_html(html, base_url)
    return find_social_in_urls(links)


WHATSAPP_PATTERNS = [
    re.compile(r"https?://wa\.me/(\+?\d{10,15})", re.I),
    re.compile(r"(?:https?:)?//wa\.me/(\+?\d{10,15})", re.I),
    re.compile(r"https?://api\.whatsapp\.com/send[?&]phone=(\d{10,15})", re.I),
    re.compile(r"whatsapp://send[?&]phone=(\d{10,15})", re.I),
    re.compile(r"web\.whatsapp\.com/send[?&]phone=(\d{10,15})", re.I),
    # JSON / plugin escaped URLs (WordPress Click to Chat, etc.)
    re.compile(r"api\\.whatsapp\\.com/send[^\"\\]*phone[=\\\":]+(\d{10,15})", re.I),
    re.compile(r"wa\\.me/(\\d{10,15})", re.I),
]

# Plugin / widget blocks that embed a WhatsApp dial number (not generic site phone)
WHATSAPP_WIDGET_PATTERNS = [
    re.compile(r"joinchat[^\"']{0,200}?phone[\"'\s:=]+(\d{10,15})", re.I),
    re.compile(r"click-to-chat[^\"']{0,200}?phone[\"'\s:=]+(\d{10,15})", re.I),
    re.compile(r"whatsapp[-_]?(?:button|chat|link)[^\"']{0,200}?(\d{10,15})", re.I),
    re.compile(r'"telephone"\s*:\s*"(\d{10,15})"[^}]{0,120}whatsapp', re.I),
    re.compile(r'whatsapp[^}]{0,120}"telephone"\s*:\s*"(\d{10,15})"', re.I),
]

CONTACT_PATH_HINTS = (
    "contact",
    "about",
    "about-us",
    "about_us",
    "get-in-touch",
    "reach-us",
    "connect",
)


def normalize_whatsapp(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 11 and digits.startswith("1"):
        return f"+{digits}"
    if len(digits) == 10:
        return f"+1{digits}"
    if digits.startswith("1") and len(digits) >= 11:
        return f"+{digits[:11]}"
    return ""


def _first_whatsapp_match(text: str) -> str:
    if not text:
        return ""
    for pat in WHATSAPP_PATTERNS:
        m = pat.search(text)
        if m:
            n = normalize_whatsapp(m.group(1))
            if n:
                return n
    for pat in WHATSAPP_WIDGET_PATTERNS:
        m = pat.search(text)
        if m:
            n = normalize_whatsapp(m.group(1))
            if n:
                return n
    return ""


def find_whatsapp(html: str) -> str:
    """Extract WhatsApp from HTML only when linked to WhatsApp (wa.me, api.whatsapp, etc.)."""
    if not html:
        return ""
    found = _first_whatsapp_match(html)
    if found:
        return found
    # href/src attributes that mention WhatsApp
    for attr in re.findall(r'(?:href|src|data-href|content)=["\']([^"\']+)["\']', html, re.I):
        low = attr.lower()
        if "whatsapp" in low or "wa.me" in low:
            n = _first_whatsapp_match(attr)
            if n:
                return n
    # JSON-LD / embedded URLs
    for url in re.findall(r"https?://[^\s\"'<>]+", html):
        low = url.lower()
        if "wa.me" in low or "whatsapp.com" in low:
            n = _first_whatsapp_match(url)
            if n:
                return n
    return ""


def _same_site(base: str, link: str) -> bool:
    try:
        b = urlparse(normalize_website_url(base)).netloc.lower().removeprefix("www.")
        l = urlparse(link).netloc.lower().removeprefix("www.")
        return not l or l == b
    except Exception:
        return False


def find_whatsapp_on_website(
    website_url: str,
    homepage_html: str,
    timeout_sec: int = 8,
    *,
    max_contact_pages: int = 5,
) -> str:
    """Homepage + contact/about subpages on same domain."""
    wa = find_whatsapp(homepage_html or "")
    if wa:
        return wa
    if not homepage_html or not website_url:
        return ""
    links = extract_links_from_html(homepage_html, website_url)
    candidates: list[str] = []
    for link in links:
        if not _same_site(website_url, link):
            continue
        low = link.lower()
        if any(h in low for h in CONTACT_PATH_HINTS):
            candidates.append(link)
    seen: set[str] = set()
    for link in candidates:
        if link in seen:
            continue
        seen.add(link)
        sub = fetch_html_page(link, timeout_sec)
        wa = find_whatsapp(sub or "")
        if wa:
            logger.info("WhatsApp found on subpage %s", link)
            return wa
        if len(seen) >= max(1, max_contact_pages):
            break
    return ""


def find_whatsapp_in_bio_text(html: str) -> str:
    """Bio / footer text: 'WhatsApp: (903) ...' or wa mention near digits."""
    if not html:
        return ""
    wa = find_whatsapp(html)
    if wa:
        return wa
    for pat in (
        re.compile(r"whatsapp\s*[:\-]?\s*(\+?\d[\d\s().-]{9,17})", re.I),
        re.compile(r"wa\.me\s*[/:]\s*(\+?\d{10,15})", re.I),
        re.compile(r"chat\s+on\s+whatsapp[^<\n]{0,30}?(\+?\d[\d\s().-]{9,17})", re.I),
    ):
        m = pat.search(html)
        if m:
            n = normalize_whatsapp(m.group(1))
            if n:
                return n
    return ""


def _fetch_social_html(url: str, timeout_sec: int) -> str:
    """Fetch public social page; may be empty if login wall."""
    try:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }
        with httpx.Client(follow_redirects=True, timeout=timeout_sec, headers=headers) as client:
            r = client.get(url)
        if r.status_code == 200:
            return r.text or ""
    except httpx.HTTPError:
        pass
    return ""


def find_whatsapp_on_social(facebook: str, instagram: str, timeout_sec: int = 8) -> str:
    """Try Facebook / Instagram page HTML for wa.me, api links, or bio text."""
    urls: list[str] = []
    if facebook:
        fb = facebook.strip()
        urls.append(fb.replace("www.facebook.com", "m.facebook.com"))
        urls.append(fb.replace("www.facebook.com", "mbasic.facebook.com"))
        urls.append(fb)
    if instagram:
        ig = instagram.rstrip("/")
        urls.append(ig + "/")
        urls.append(ig.replace("www.instagram.com", "m.instagram.com") + "/")
    seen: set[str] = set()
    for url in urls:
        if url in seen:
            continue
        seen.add(url)
        html = _fetch_social_html(url, timeout_sec) or fetch_html_page(url, timeout_sec)
        wa = find_whatsapp_in_bio_text(html or "")
        if wa:
            logger.info("WhatsApp found on social page %s", url)
            return wa
    return ""


def resolve_whatsapp_site_social_only(
    website_url: str,
    website_html: Optional[str],
    facebook: str,
    instagram: str,
    timeout_sec: int = 8,
    *,
    max_contact_pages: int = 5,
    fetch_social: bool = True,
) -> str:
    """Website (+ contact pages) → Facebook → Instagram. No Maps phone in WhatsApp column."""
    wa = find_whatsapp(website_html or "")
    if wa:
        return wa
    wa = find_whatsapp_on_website(
        website_url, website_html or "", timeout_sec, max_contact_pages=max_contact_pages
    )
    if wa:
        return wa
    if fetch_social:
        return find_whatsapp_on_social(facebook, instagram, timeout_sec)
    return ""


def resolve_whatsapp(
    website_url: str,
    website_html: Optional[str],
    facebook: str,
    instagram: str,
    timeout_sec: int = 8,
    maps_text: str = "",
) -> str:
    """Maps panel → website (+ contact pages) → Facebook → Instagram."""
    wa = find_whatsapp(maps_text or "")
    if wa:
        return wa
    wa = find_whatsapp_on_website(website_url, website_html or "", timeout_sec)
    if wa:
        return wa
    return find_whatsapp_on_social(facebook, instagram, timeout_sec)


MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
)
DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)


def _fetch_for_validation(url: str, kind: str, timeout_sec: int = 8) -> tuple[int, str, str]:
    """Returns status, final_url, body snippet."""
    urls = [url]
    if kind == "facebook" and "www.facebook.com" in url:
        urls.append(url.replace("www.facebook.com", "m.facebook.com"))
    header_sets = (
        {"User-Agent": MOBILE_UA, "Accept-Language": "en-US,en;q=0.9"},
        {"User-Agent": DESKTOP_UA, "Accept-Language": "en-US,en;q=0.9"},
    )
    last_status = 0
    for headers in header_sets:
        for u in urls:
            try:
                with httpx.Client(follow_redirects=True, timeout=timeout_sec, headers=headers) as client:
                    r = client.get(u)
                last_status = r.status_code
                return r.status_code, str(r.url), (r.text or "")[:12000]
            except httpx.HTTPError:
                continue
    return last_status, url, ""


def _social_ok(url: str, kind: str, timeout_sec: int = 8) -> bool:
    if not url:
        return False
    if kind == "facebook" and not normalize_facebook_url(url):
        return False
    if kind == "instagram" and not normalize_instagram_url(url):
        return False
    status, final, body = _fetch_for_validation(url, kind, timeout_sec)
    final_low = final.lower()
    if "facebook.com/login" in final_low or "instagram.com/accounts/login" in final_low:
        return False
    if status == 404:
        return False
    if status >= 400:
        return False
    low = body.lower()
    if kind == "facebook":
        if "page isn't available" in low or "content not found" in low:
            return False
        if "this page isn't available" in low:
            return False
    if kind == "instagram":
        if "sorry, this page isn't available" in low:
            return False
    return True


def validate_social_links(
    facebook: str,
    instagram: str,
    *,
    max_workers: int = 2,
    timeout_sec: int = 8,
) -> tuple[bool, str, str, str]:
    """Returns ok, reason, normalized_facebook, normalized_instagram."""
    fb = normalize_facebook_url(facebook)
    ig = normalize_instagram_url(instagram)
    if not fb or not ig:
        return False, "missing_social", "", ""
    from concurrent.futures import ThreadPoolExecutor

    workers = max(2, min(max_workers, 2))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        fb_f = pool.submit(_social_ok, fb, "facebook", timeout_sec)
        ig_f = pool.submit(_social_ok, ig, "instagram", timeout_sec)
        fb_ok, ig_ok = fb_f.result(), ig_f.result()
    if not fb_ok:
        return False, "facebook_not_working", fb, ig
    if not ig_ok:
        return False, "instagram_not_working", fb, ig
    return True, "", fb, ig


def enrich_social_from_maps_and_site(
    maps_text: str,
    website_html: Optional[str],
    website_url: str,
) -> tuple[str, str]:
    """Returns facebook, instagram (WhatsApp resolved separately)."""
    fb, ig = find_social_in_urls(re.findall(r"https?://[^\s\"'<>]+", maps_text or ""))
    if website_html:
        wfb, wig = find_social_links_from_website(website_html, website_url)
        fb = fb or wfb
        ig = ig or wig
    return fb, ig
