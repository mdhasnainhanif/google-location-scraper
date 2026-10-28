"""Load scraper configuration from config.yaml."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

_PKG_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _PKG_DIR.parent
_CONFIG_PATH = _PKG_DIR / "config.yaml"


@dataclass
class Settings:
    category_name: str
    country: str
    target_states: list[str]
    total_leads_target: int
    min_rating: float
    min_review_count: int
    search_keywords: list[str]
    max_leads_per_county_pass1: int
    max_leads_per_county_pass2: int
    maps_action_delay_min_sec: float
    maps_action_delay_max_sec: float
    website_timeout_sec: int
    website_workers: int
    social_validate_workers: int
    max_results_per_county_search: int
    maps_scroll_rounds: int
    counties_data_file: Path
    output_dir: Path
    output_csv: Path
    output_xlsx: Path
    progress_file: Path
    log_file: Path
    headless: bool
    user_agents: list[str]
    workers: int
    worker_id: int
    whatsapp_phone_fallback: bool
    require_verified_whatsapp: bool
    mandatory_whatsapp: bool
    whatsapp_site_social_only: bool
    whatsapp_playwright_scan: bool
    whatsapp_max_contact_pages: int
    maps_page_timeout_ms: int
    social_validate_timeout_sec: int
    max_keyword_searches_per_county: int
    website_fetch_retries: int
    whatsapp_social_fetch: bool
    whatsapp_checker_url: str
    export_state: str
    output_columns: list[str]
    repo_root: Path = field(default=_REPO_ROOT)

    def resolve(self, rel: str | Path) -> Path:
        p = Path(rel)
        if p.is_absolute():
            return p
        return self.repo_root / p


def load_settings(config_path: Path | None = None) -> Settings:
    path = config_path or _CONFIG_PATH
    with open(path, encoding="utf-8") as f:
        raw: dict[str, Any] = yaml.safe_load(f)

    repo = _REPO_ROOT

    def rp(rel: str) -> Path:
        return repo / rel

    return Settings(
        category_name=str(raw["CATEGORY_NAME"]),
        country=str(raw["COUNTRY"]),
        target_states=list(raw["TARGET_STATES"]),
        total_leads_target=int(raw["TOTAL_LEADS_TARGET"]),
        min_rating=float(raw["MIN_RATING"]),
        min_review_count=int(raw["MIN_REVIEW_COUNT"]),
        search_keywords=list(raw["SEARCH_KEYWORDS"]),
        max_leads_per_county_pass1=int(raw["MAX_LEADS_PER_COUNTY_PASS1"]),
        max_leads_per_county_pass2=int(raw["MAX_LEADS_PER_COUNTY_PASS2"]),
        maps_action_delay_min_sec=float(raw["MAPS_ACTION_DELAY_MIN_SEC"]),
        maps_action_delay_max_sec=float(raw["MAPS_ACTION_DELAY_MAX_SEC"]),
        website_timeout_sec=int(raw["WEBSITE_TIMEOUT_SEC"]),
        website_workers=int(raw["WEBSITE_WORKERS"]),
        social_validate_workers=int(raw["SOCIAL_VALIDATE_WORKERS"]),
        max_results_per_county_search=int(raw["MAX_RESULTS_PER_COUNTY_SEARCH"]),
        maps_scroll_rounds=int(raw["MAPS_SCROLL_ROUNDS"]),
        counties_data_file=rp(raw["COUNTIES_DATA_FILE"]),
        output_dir=rp(raw["OUTPUT_DIR"]),
        output_csv=rp(raw["OUTPUT_CSV"]),
        output_xlsx=rp(raw["OUTPUT_XLSX"]),
        progress_file=rp(raw["PROGRESS_FILE"]),
        log_file=rp(raw["LOG_FILE"]),
        headless=bool(raw.get("HEADLESS", True)),
        user_agents=list(raw["USER_AGENTS"]),
        workers=int(raw.get("WORKERS", 1)),
        worker_id=int(raw.get("WORKER_ID", 0)),
        whatsapp_phone_fallback=bool(raw.get("WHATSAPP_PHONE_FALLBACK", False)),
        require_verified_whatsapp=bool(raw.get("REQUIRE_VERIFIED_WHATSAPP", False)),
        mandatory_whatsapp=bool(raw.get("MANDATORY_WHATSAPP", False)),
        whatsapp_site_social_only=bool(raw.get("WHATSAPP_SITE_SOCIAL_ONLY", False)),
        whatsapp_playwright_scan=bool(raw.get("WHATSAPP_PLAYWRIGHT_SCAN", True)),
        whatsapp_max_contact_pages=int(raw.get("WHATSAPP_MAX_CONTACT_PAGES", 5)),
        maps_page_timeout_ms=int(raw.get("MAPS_PAGE_TIMEOUT_MS", 28000)),
        social_validate_timeout_sec=int(
            raw.get("SOCIAL_VALIDATE_TIMEOUT_SEC", raw.get("WEBSITE_TIMEOUT_SEC", 8))
        ),
        max_keyword_searches_per_county=int(raw.get("MAX_KEYWORD_SEARCHES_PER_COUNTY", 0)),
        website_fetch_retries=int(raw.get("WEBSITE_FETCH_RETRIES", 2)),
        whatsapp_social_fetch=bool(raw.get("WHATSAPP_SOCIAL_FETCH", True)),
        whatsapp_checker_url=str(raw.get("WHATSAPP_CHECKER_URL", "https://checknumber.ai/tools/WhatsApp-number-checker")),
        export_state=str(raw.get("EXPORT_STATE") or (list(raw["TARGET_STATES"])[0])),
        output_columns=list(raw.get("OUTPUT_COLUMNS") or OUTPUT_COLUMNS),
    )


OUTPUT_COLUMNS = [
    "Business Name",
    "State",
    "County",
    "Full Address / Location",
    "Phone Number",
    "Website",
    "Facebook URL",
    "Instagram URL",
    "WhatsApp Number",
    "Google Rating",
    "Review Count",
    "Google Maps URL",
]
