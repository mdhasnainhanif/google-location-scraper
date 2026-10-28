"""Quality filters for construction leads."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from construction_business_us.dedupe import is_duplicate
from construction_business_us.progress import ProgressState
from construction_business_us.settings import Settings
from construction_business_us.social import validate_social_links
from construction_business_us.website import check_website_html, normalize_website_url, validate_website

CONSTRUCTION_TERMS = (
    "construction",
    "contractor",
    "builder",
    "building",
    "remodel",
    "renovation",
    "general contractor",
    "commercial construction",
    "residential construction",
)

EXCLUDE_TERMS = (
    "hardware store",
    "equipment rental",
    "staffing",
    "job board",
    "directory",
    "supply",
    "home depot",
    "lowe's",
    "career",
)


@dataclass
class RawLead:
    name: str
    category: str
    address: str
    phone: str
    website: str
    rating: float
    review_count: int
    maps_url: str
    status: str
    maps_panel_text: str


def parse_rating(text: str) -> float:
    m = re.search(r"(\d+\.?\d*)\s*(?:stars?|\()", text or "", re.I)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass
    return 0.0


def parse_review_count(text: str) -> int:
    m = re.search(r"([\d,]+)\s*reviews?", text or "", re.I)
    if m:
        return int(m.group(1).replace(",", ""))
    return 0


def is_construction_business(name: str, category: str) -> bool:
    blob = f"{name} {category}".lower()
    if any(x in blob for x in EXCLUDE_TERMS):
        return False
    return any(t in blob for t in CONSTRUCTION_TERMS)


def prefilter_raw_lead(lead: RawLead, settings: Settings) -> str:
    """Cheap checks before website/social HTTP (Maps data only)."""
    if "permanently closed" in (lead.status or "").lower():
        return "permanently_closed"
    if "temporarily closed" in (lead.status or "").lower():
        return "temporarily_closed"
    if lead.rating < settings.min_rating:
        return "low_rating"
    if lead.review_count < settings.min_review_count:
        return "low_review_count"
    if not (lead.phone or "").strip():
        return "missing_phone"
    from construction_business_us.county_verify import extract_zip

    if not extract_zip(lead.address):
        return "missing_address_zip"
    if not is_construction_business(lead.name, lead.category):
        return "not_construction"
    if not normalize_website_url(lead.website):
        return "missing_website"
    return ""


def build_export_row(
    settings: Settings,
    lead: RawLead,
    county: str,
    facebook: str,
    instagram: str,
    whatsapp: str,
    email: str,
) -> dict:
    from construction_business_us.dedupe import format_phone_display
    from construction_business_us.social import normalize_whatsapp

    all_fields = {
        "Business Name": lead.name.strip(),
        "Email": (email or "").strip(),
        "Website": lead.website.strip(),
        "WhatsApp Number": normalize_whatsapp(whatsapp) or "",
        "Phone Number": format_phone_display(lead.phone),
        "Facebook ID Link": facebook,
        "Instagram ID Link": instagram,
        "Facebook URL": facebook,
        "Instagram URL": instagram,
        "US State": settings.export_state,
        "County Name": county,
        "State": settings.export_state,
        "County": county,
        "Full Address / Location": lead.address.strip(),
        "Google Rating": lead.rating,
        "Review Count": lead.review_count,
        "Google Maps URL": lead.maps_url,
    }
    return {col: all_fields.get(col, "") for col in settings.output_columns}


def apply_filters(
    lead: RawLead,
    settings: Settings,
    progress: ProgressState,
    county_name: str,
    website_html: Optional[str],
    facebook: str,
    instagram: str,
    whatsapp: str,
    email: str = "",
) -> tuple[bool, str, Optional[dict]]:
    pre = prefilter_raw_lead(lead, settings)
    if pre:
        return False, pre, None

    if is_duplicate(progress, lead.phone, lead.website, lead.name, lead.address):
        return False, "duplicate", None

    if website_html:
        ok_site, reason = check_website_html(website_html)
    else:
        ok_site, reason, _ = validate_website(
            lead.website,
            settings.website_timeout_sec,
            max_attempts=settings.website_fetch_retries,
        )
    if not ok_site:
        return False, reason, None

    ok_soc, soc_reason, facebook, instagram = validate_social_links(
        facebook,
        instagram,
        max_workers=settings.social_validate_workers,
        timeout_sec=settings.social_validate_timeout_sec,
    )
    if not ok_soc:
        return False, soc_reason, None

    from construction_business_us.county_verify import verify_county
    from construction_business_us.dedupe import register_lead
    from construction_business_us.social import normalize_whatsapp

    wa_norm = normalize_whatsapp(whatsapp) or ""
    if settings.mandatory_whatsapp and not wa_norm:
        return False, "no_verified_whatsapp", None

    county_ok, county = verify_county(county_name, lead.address)
    if not county_ok:
        return False, "county_mismatch", None

    row = build_export_row(settings, lead, county, facebook, instagram, whatsapp, email)
    register_lead(progress, lead.phone, lead.website, lead.name, lead.address)
    return True, "", row
