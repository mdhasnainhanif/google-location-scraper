"""Cross-check county from search context vs address (ZIP)."""

from __future__ import annotations

import logging
import re
from functools import lru_cache

logger = logging.getLogger("construction_business_us")

try:
    import pgeocode

    _NOMI = pgeocode.Nominatim("us")
except Exception:
    _NOMI = None


@lru_cache(maxsize=4096)
def county_from_zip(zip_code: str) -> str:
    if not _NOMI or not zip_code:
        return ""
    z = zip_code.strip()[:5]
    if not re.fullmatch(r"\d{5}", z):
        return ""
    try:
        row = _NOMI.query_postal_code(z)
        if row is None or str(row.county_name) == "nan":
            return ""
        name = str(row.county_name)
        return name.replace(" County", "").strip()
    except Exception:
        return ""


def extract_zip(address: str) -> str:
    m = re.search(r"\b(\d{5})(?:-\d{4})?\b", address or "")
    return m.group(1) if m else ""


def verify_county(expected_county: str, address: str) -> tuple[bool, str]:
    """
    Returns (ok, resolved_county).
    Prefer ZIP-derived county when available; reject clear mismatches vs search county.
    """
    exp = expected_county.replace(" County", "").strip()
    z = extract_zip(address)
    from_zip = county_from_zip(z) if z else ""
    if from_zip:
        if from_zip.lower() == exp.lower():
            return True, exp
        logger.info("County mismatch: search=%s address_zip_county=%s zip=%s", exp, from_zip, z)
        return False, from_zip
    # No ZIP — trust search context
    return True, exp
