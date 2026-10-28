"""Playwright browser setup (aligned with repo's Playwright/Chromium stack)."""

from __future__ import annotations

import logging
import random
import time
from contextlib import contextmanager
from typing import Iterator

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright

from construction_business_us.settings import Settings

logger = logging.getLogger("construction_business_us")


def random_delay(settings: Settings) -> None:
    time.sleep(
        random.uniform(settings.maps_action_delay_min_sec, settings.maps_action_delay_max_sec)
    )


def pick_user_agent(settings: Settings) -> str:
    return random.choice(settings.user_agents)


@contextmanager
def maps_browser(settings: Settings) -> Iterator[tuple[Playwright, Browser, BrowserContext, Page]]:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=settings.headless)
        context = browser.new_context(
            user_agent=pick_user_agent(settings),
            locale="en-US",
            viewport={"width": 1280, "height": 900},
        )
        page = context.new_page()
        try:
            yield pw, browser, context, page
        finally:
            context.close()
            browser.close()


def dismiss_consent_if_present(page: Page) -> None:
    """Click common Google consent buttons; never raise."""
    selectors = [
        'button:has-text("Accept all")',
        'button:has-text("I agree")',
        'button:has-text("Accept")',
        'form[action*="consent"] button',
    ]
    for sel in selectors:
        try:
            btn = page.locator(sel).first
            if btn.is_visible(timeout=1500):
                btn.click(timeout=3000)
                return
        except Exception:
            continue


def detect_captcha_or_block(page: Page) -> bool:
    text = page.content().lower()
    needles = ("unusual traffic", "captcha", "recaptcha", "not a robot")
    return any(n in text for n in needles)
