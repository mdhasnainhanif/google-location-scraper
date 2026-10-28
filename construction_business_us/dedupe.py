"""Deduplication helpers."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from construction_business_us.progress import ProgressState


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) == 10:
        return f"+1{digits}"
    return digits


def format_phone_display(phone: str) -> str:
    """E.164 US (+1XXXXXXXXXX) for CSV export and WhatsApp."""
    n = normalize_phone(phone)
    if len(n) == 12 and n.startswith("+1"):
        return n
    return (phone or "").strip()


def domain_from_url(url: str) -> str:
    if not url:
        return ""
    u = url.strip()
    if not u.startswith("http"):
        u = "https://" + u
    try:
        host = urlparse(u).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def normalize_business_name(name: str) -> str:
    n = (name or "").lower()
    n = re.sub(r"[^\w\s]", "", n)
    n = re.sub(r"\s+", " ", n).strip()
    return n


def normalize_address_key(addr: str) -> str:
    a = (addr or "").lower()
    a = re.sub(r"[^\w\s]", "", a)
    a = re.sub(r"\s+", " ", a).strip()
    return a


def is_duplicate(state: ProgressState, phone: str, website: str, name: str, address: str) -> bool:
    ph = normalize_phone(phone)
    if ph and ph in state.seen_phones:
        return True
    dom = domain_from_url(website)
    if dom and dom in state.seen_domains:
        return True
    key = f"{normalize_business_name(name)}|{normalize_address_key(address)}"
    if key.strip("|") and key in state.seen_name_addr:
        return True
    return False


def register_lead(state: ProgressState, phone: str, website: str, name: str, address: str) -> None:
    ph = normalize_phone(phone)
    if ph:
        state.seen_phones.add(ph)
    dom = domain_from_url(website)
    if dom:
        state.seen_domains.add(dom)
    key = f"{normalize_business_name(name)}|{normalize_address_key(address)}"
    if key.strip("|"):
        state.seen_name_addr.add(key)
