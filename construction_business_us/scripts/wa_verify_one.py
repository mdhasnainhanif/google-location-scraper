#!/usr/bin/env python3
"""Subprocess: check one E.164 on WhatsApp Web. Prints yes|no|unknown|unlinked."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from construction_business_us.whatsapp_web_check import is_active_on_whatsapp


def main() -> int:
    if len(sys.argv) < 2:
        print("unknown", file=sys.stderr)
        return 2
    phone = sys.argv[1].strip()
    result = is_active_on_whatsapp(phone)
    if result is True:
        print("yes")
        return 0
    if result is False:
        print("no")
        return 0
    if result is None:
        print("unlinked")
        return 1
    print("unknown")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
