"""Extract business email from website HTML."""

from __future__ import annotations

import re

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

JUNK_LOCAL = (
    "example.com",
    "sentry.io",
    "wixpress.com",
    "wordpress.com",
    "godaddy.com",
    "squarespace.com",
    "email.com",
    "yoursite.com",
    "domain.com",
    "wix.com",
    "u003e",
)


def extract_email(html: str | None) -> str:
    if not html:
        return ""
    found: list[str] = []
    for m in EMAIL_RE.findall(html):
        em = m.lower().strip(".")
        if any(j in em for j in JUNK_LOCAL):
            continue
        if em.startswith("noreply") or em.startswith("no-reply"):
            continue
        found.append(m)
    # Prefer info@ / contact@ / office@
    for prefix in ("info@", "contact@", "office@", "hello@", "sales@"):
        for em in found:
            if em.lower().startswith(prefix):
                return em
    return found[0] if found else ""
