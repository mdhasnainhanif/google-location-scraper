"""Orchestrate county-wise construction lead scraping."""

from __future__ import annotations

import argparse
import logging
import os
import random
import sys
import time
from pathlib import Path

from construction_business_us.browser import maps_browser, random_delay
from construction_business_us.counties import County, load_counties
from construction_business_us.export import rewrite_xlsx_from_csv, save_lead
from construction_business_us.file_lock import file_lock, lock_path_for
from construction_business_us.filters import RawLead, apply_filters, prefilter_raw_lead
from construction_business_us.logging_utils import setup_logging
from construction_business_us.maps_scraper import extract_maps_data, iter_keyword_queries, search_county
from construction_business_us.progress import ProgressState, load_progress, save_progress
from construction_business_us.resume_sync import sync_progress_from_csv
from construction_business_us.settings import Settings, load_settings
from construction_business_us.social import enrich_social_from_maps_and_site, resolve_whatsapp
from construction_business_us.email import extract_email
from construction_business_us.website import fetch_html, normalize_website_url
from construction_business_us.workers import shard_counties

logger = logging.getLogger("construction_business_us")


def _global_target_reached(settings: Settings) -> bool:
    lock = lock_path_for(settings.progress_file)
    with file_lock(lock):
        progress = load_progress(settings.progress_file)
        return progress.saved_leads >= settings.total_leads_target


def process_one_lead(
    raw: RawLead,
    county: County,
    settings: Settings,
    progress: ProgressState,
    page=None,
) -> tuple[bool, str]:
    """Website fetch + social enrich + filters."""
    if _global_target_reached(settings):
        return False, "target_reached"

    early = prefilter_raw_lead(raw, settings)
    if early:
        lock = lock_path_for(settings.progress_file)
        with file_lock(lock):
            progress = load_progress(settings.progress_file)
            progress.record_skip(early)
            save_progress(settings.progress_file, progress)
        logger.info("SKIP: %s — %s", raw.name, early)
        return False, early

    lock = lock_path_for(settings.progress_file)
    with file_lock(lock):
        progress = load_progress(settings.progress_file)
        if progress.saved_leads >= settings.total_leads_target:
            return False, "target_reached"
        from construction_business_us.dedupe import is_duplicate

        if is_duplicate(progress, raw.phone, raw.website, raw.name, raw.address):
            progress.record_skip("duplicate")
            save_progress(settings.progress_file, progress)
            logger.info("SKIP: %s — duplicate", raw.name)
            return False, "duplicate"

    from construction_business_us.county_verify import verify_county

    county_ok, _ = verify_county(county.name, raw.address)
    if not county_ok:
        lock = lock_path_for(settings.progress_file)
        with file_lock(lock):
            progress = load_progress(settings.progress_file)
            progress.record_skip("county_mismatch")
            save_progress(settings.progress_file, progress)
        logger.info("SKIP: %s — county_mismatch", raw.name)
        return False, "county_mismatch"

    site_url = normalize_website_url(raw.website)
    raw.website = site_url
    html = (
        fetch_html(
            site_url,
            settings.website_timeout_sec,
            max_attempts=settings.website_fetch_retries,
        )
        if site_url
        else None
    )
    fb, ig = enrich_social_from_maps_and_site(raw.maps_panel_text, html, site_url)
    from construction_business_us.social import normalize_facebook_url, normalize_instagram_url

    if not normalize_facebook_url(fb) or not normalize_instagram_url(ig):
        lock = lock_path_for(settings.progress_file)
        with file_lock(lock):
            progress = load_progress(settings.progress_file)
            progress.record_skip("missing_social")
            save_progress(settings.progress_file, progress)
        logger.info("SKIP: %s — missing_social", raw.name)
        return False, "missing_social"

    email = extract_email(html)

    if settings.require_verified_whatsapp:
        if page is None:
            wa = ""
        else:
            from construction_business_us.whatsapp_verify import find_verified_whatsapp

            wa = find_verified_whatsapp(
                page,
                raw.phone,
                raw.maps_panel_text,
                site_url,
                html,
                fb,
                ig,
                settings.website_timeout_sec,
                settings.whatsapp_checker_url,
            )
    else:
        if settings.whatsapp_site_social_only:
            from construction_business_us.social import resolve_whatsapp_site_social_only

            wa = resolve_whatsapp_site_social_only(
                site_url,
                html,
                fb,
                ig,
                settings.website_timeout_sec,
                max_contact_pages=settings.whatsapp_max_contact_pages,
                fetch_social=settings.whatsapp_social_fetch,
            )
        else:
            wa = resolve_whatsapp(
                site_url,
                html,
                fb,
                ig,
                settings.website_timeout_sec,
                maps_text=raw.maps_panel_text,
            )
        if not wa and page is not None and settings.whatsapp_playwright_scan:
            from construction_business_us.whatsapp_browser import scan_whatsapp_playwright

            wa = scan_whatsapp_playwright(page, site_url, fb, ig, timeout_ms=settings.website_timeout_sec * 1000)
        if not wa and settings.whatsapp_phone_fallback and not settings.whatsapp_site_social_only:
            from construction_business_us.whatsapp_browser import whatsapp_from_phone_column

            wa = whatsapp_from_phone_column(raw.phone)

    if settings.mandatory_whatsapp and not wa:
        lock = lock_path_for(settings.progress_file)
        with file_lock(lock):
            progress = load_progress(settings.progress_file)
            progress.record_skip("no_verified_whatsapp")
            save_progress(settings.progress_file, progress)
        logger.info("SKIP: %s — no_verified_whatsapp", raw.name)
        return False, "no_verified_whatsapp"

    lock = lock_path_for(settings.progress_file)
    with file_lock(lock):
        progress = load_progress(settings.progress_file)
        if progress.saved_leads >= settings.total_leads_target:
            return False, "target_reached"
        ok, reason, row = apply_filters(
            raw, settings, progress, county.name, html, fb, ig, wa, email
        )
        if ok and row:
            save_lead(
                settings.output_csv,
                settings.output_xlsx,
                row,
                columns=settings.output_columns,
                write_xlsx=False,
            )
            progress.saved_leads += 1
            progress.county_lead_counts[county.name] = progress.county_lead_counts.get(county.name, 0) + 1
            save_progress(settings.progress_file, progress)
            logger.info("ACCEPTED: %s (%s County)", row["Business Name"], county.name)
            return True, ""
        progress.record_skip(reason or "rejected")
        save_progress(settings.progress_file, progress)
    logger.info("SKIP: %s — %s", raw.name, reason)
    return False, reason or "rejected"


def scrape_county(
    page,
    county: County,
    settings: Settings,
    progress: ProgressState,
    max_take: int,
    pass_label: str,
) -> int:
    taken = 0
    if taken >= max_take:
        return 0
    keyword_queries = 0
    for query in iter_keyword_queries(settings, county.full_name, county.state):
        if _global_target_reached(settings):
            break
        if taken >= max_take:
            break
        if (
            settings.max_keyword_searches_per_county > 0
            and keyword_queries >= settings.max_keyword_searches_per_county
        ):
            break
        keyword_queries += 1
        try:
            place_urls = search_county(page, query, settings)
        except Exception as e:
            logger.exception("search_county failed %s: %s", county.name, e)
            continue
        for purl in place_urls:
            if _global_target_reached(settings) or taken >= max_take:
                break
            try:
                raw = extract_maps_data(page, purl, settings)
            except Exception as e:
                logger.exception("extract_maps_data failed: %s", e)
                continue
            if not raw:
                progress.record_skip("parse_failed")
                continue
            try:
                ok, _ = process_one_lead(raw, county, settings, progress, page)
            except Exception as e:
                logger.exception("process_one_lead failed: %s", e)
                progress.record_skip("processing_error")
                continue
            if ok:
                taken += 1
            elif _global_target_reached(settings):
                break
        random_delay(settings)
    logger.info("County %s (%s): added %s leads", county.name, pass_label, taken)
    return taken


def counties_for_pass(
    all_counties: list[County],
    progress: ProgressState,
    pass_num: int,
    limit: int | None,
) -> list[County]:
    if pass_num == 1:
        done = set(progress.counties_pass1_done)
        pending = [c for c in all_counties if c.name not in done]
        random.shuffle(pending)
        ordered = pending
    else:
        done = set(progress.counties_pass2_done)
        pending = [c for c in all_counties if c.name not in done]
        pending.sort(key=lambda c: (-c.population, c.name))
        ordered = pending
    if limit:
        return ordered[:limit]
    return ordered


def run_pipeline(settings: Settings, test_counties: int | None = None) -> int:
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    os.environ["CONSTRUCTION_WHATSAPP_CACHE"] = str(
        settings.output_dir / "whatsapp_verify_cache.json"
    )
    os.environ["CONSTRUCTION_WA_VERIFY_LOCK"] = str(settings.output_dir / "wa_verify.lock")
    setup_logging(settings.log_file, settings.worker_id, settings.workers)
    logger.info(
        "Starting %s (worker %s/%s)",
        settings.category_name,
        settings.worker_id + 1,
        settings.workers,
    )

    if not settings.counties_data_file.exists():
        logger.error("Missing counties file: %s — run scripts/build_texas_counties.py", settings.counties_data_file)
        return 1

    all_counties = load_counties(settings.counties_data_file)
    counties = shard_counties(all_counties, settings.worker_id, settings.workers)
    if test_counties:
        counties = counties[:test_counties]
    logger.info("Assigned %s counties on this worker", len(counties))

    lock = lock_path_for(settings.progress_file)
    with file_lock(lock):
        existing = load_progress(settings.progress_file)
        progress = ProgressState(
            counties_pass1_done=list(existing.counties_pass1_done),
            counties_pass2_done=list(existing.counties_pass2_done),
            skip_reasons=dict(existing.skip_reasons),
        )
        sync_progress_from_csv(settings.output_csv, progress)
        save_progress(settings.progress_file, progress)

    max_pass1 = settings.max_leads_per_county_pass1
    max_pass2 = settings.max_leads_per_county_pass2

    sweep = 0
    with maps_browser(settings) as (_pw, _browser, _ctx, page):
        while not _global_target_reached(settings):
            sweep += 1
            if sweep > 25:
                logger.warning("Stopping after %s county sweeps (target not reached)", sweep)
                break
            if sweep > 1:
                logger.info("County sweep %s (saved leads below target)", sweep)
            sweep_added = False
            for pass_num, max_per in ((1, max_pass1), (2, max_pass2)):
                if _global_target_reached(settings):
                    break
                if test_counties and pass_num > 1:
                    break
                with file_lock(lock):
                    progress = load_progress(settings.progress_file)
                batch = counties_for_pass(counties, progress, pass_num, None)
                for county in batch:
                    if _global_target_reached(settings):
                        break
                    with file_lock(lock):
                        progress = load_progress(settings.progress_file)
                        done_key = progress.counties_pass1_done if pass_num == 1 else progress.counties_pass2_done
                        if county.name in done_key:
                            continue
                    logger.info("Processing county: %s (pass %s)", county.full_name, pass_num)
                    try:
                        added = scrape_county(page, county, settings, progress, max_per, f"pass{pass_num}")
                        if added:
                            sweep_added = True
                    except Exception as e:
                        logger.exception("County scrape error: %s", e)
                    with file_lock(lock):
                        progress = load_progress(settings.progress_file)
                        done_key = progress.counties_pass1_done if pass_num == 1 else progress.counties_pass2_done
                        if county.name not in done_key:
                            done_key.append(county.name)
                        save_progress(settings.progress_file, progress)
            if _global_target_reached(settings):
                break
            with file_lock(lock):
                progress = load_progress(settings.progress_file)
                shard_done_p2 = all(c.name in progress.counties_pass2_done for c in counties)
            if not shard_done_p2:
                continue
            if not sweep_added:
                logger.info("Pass 2 complete on this worker with no new leads; clearing pass 2 for another sweep")
            with file_lock(lock):
                progress = load_progress(settings.progress_file)
                progress.counties_pass2_done = [
                    c for c in progress.counties_pass2_done if c not in {x.name for x in counties}
                ]
                save_progress(settings.progress_file, progress)

    with file_lock(lock):
        rewrite_xlsx_from_csv(
            settings.output_csv, settings.output_xlsx, settings.output_columns
        )
        progress = load_progress(settings.progress_file)
    _print_summary(progress, counties)
    return 0 if progress.saved_leads >= settings.total_leads_target or test_counties else 0


def _print_summary(progress: ProgressState, counties: list[County]) -> None:
    covered = len([c for c in counties if progress.county_lead_counts.get(c.name, 0) > 0])
    logger.info("========== RUN SUMMARY ==========")
    logger.info("Total leads saved: %s", progress.saved_leads)
    logger.info("Counties with at least one lead: %s / %s", covered, len(counties))
    if progress.skip_reasons:
        logger.info("Skipped by reason:")
        for reason, cnt in sorted(progress.skip_reasons.items(), key=lambda x: -x[1]):
            logger.info("  %s: %s", reason, cnt)
    logger.info("=================================")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Construction Business in US — Texas county lead scraper")
    parser.add_argument(
        "--test-counties",
        type=int,
        default=0,
        help="Limit to N counties (smoke test)",
    )
    parser.add_argument("--config", type=Path, default=None, help="Path to config.yaml")
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Delete progress + output CSV/XLSX before run (clean start)",
    )
    parser.add_argument("--worker-id", type=int, default=None, help="0-based worker index (multi-container)")
    parser.add_argument("--workers", type=int, default=None, help="Total parallel workers (default: config WORKERS)")
    args = parser.parse_args(argv)

    settings = load_settings(args.config)
    if args.workers is not None:
        settings.workers = args.workers
    if args.worker_id is not None:
        settings.worker_id = args.worker_id
    if settings.workers > 1 and (settings.worker_id < 0 or settings.worker_id >= settings.workers):
        parser.error(f"--worker-id must be 0..{settings.workers - 1}")
    if args.fresh:
        for p in (settings.progress_file, settings.output_csv, settings.output_xlsx):
            if p.exists():
                p.unlink()
    test_n = args.test_counties if args.test_counties > 0 else None
    return run_pipeline(settings, test_counties=test_n)


if __name__ == "__main__":
    sys.exit(main())
