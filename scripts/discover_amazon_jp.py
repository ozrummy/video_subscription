#!/usr/bin/env python3
"""Discover streaming Amazon Prime Video Japan ASINs across browse categories.

Polite, resumable ASIN harvester that collects Prime Video Japan title ASINs from
category / search result pages and stores them in SQLite (`titles` table as queued
stubs) so `fetch_amazon_specs.py --from-db --discover-seasons` can enrich every title
with exact UHD / HDR / Dolby Vision / Dolby Atmos / 5.1ch / viewing-tier specs.

Usage:
    # Harvest ASINs across built-in Prime Video Japan categories (3 pages per category)
    python scripts/discover_amazon_jp.py --pages-per-category 3

    # Harvest specific custom Amazon JP Prime Video search/browse URLs
    python scripts/discover_amazon_jp.py --url "https://www.amazon.co.jp/s?i=instant-video&bbn=3535604051&rh=p_n_ways_to_watch%3A3746330051" --pages-per-category 5

    # Use Playwright Chromium for JS-rendered shelves/listings
    python scripts/discover_amazon_jp.py --playwright --pages-per-category 5

Important:
    Run from a local residential IP with polite delays. Stops immediately and saves
    progress if Amazon presents a CAPTCHA / bot check (never attempts to bypass).
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import requests
from dotenv import load_dotenv

from db import DEFAULT_DB_PATH, get_connection, record_scrape_status, upsert_title
from fetch_amazon_specs import (
    BotCheckDetected,
    build_http_session,
    extract_asins_from_listing_html,
    fetch_html_playwright,
    fetch_html_requests,
)

# Built-in Amazon Japan Prime Video browse/search entry points (Prime見放題を中心に網羅)
DEFAULT_CATEGORY_URLS: list[tuple[str, str, str]] = [
    # (category_key, default_media_type, amazon_jp_search_url)
    (
        "prime_movies_popular",
        "movie",
        "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478403051%2Cp_n_ways_to_watch%3A3746330051&s=popularity-rank",
    ),
    (
        "prime_movies_newest",
        "movie",
        "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478403051%2Cp_n_ways_to_watch%3A3746330051&s=date-desc-rank",
    ),
    (
        "prime_tv_popular",
        "series",
        "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478404051%2Cp_n_ways_to_watch%3A3746330051&s=popularity-rank",
    ),
    (
        "prime_tv_newest",
        "series",
        "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478404051%2Cp_n_ways_to_watch%3A3746330051&s=date-desc-rank",
    ),
    (
        "prime_anime_popular",
        "series",
        "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478407051%2Cp_n_ways_to_watch%3A3746330051&s=popularity-rank",
    ),
    (
        "prime_uhd_movies",
        "movie",
        "https://www.amazon.co.jp/s?i=instant-video&k=4K+UHD&rh=n%3A2351649051%2Cp_n_ways_to_watch%3A3746330051",
    ),
    (
        "prime_all_rent_buy_popular",
        "movie",
        "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051&s=popularity-rank",
    ),
]


def with_page_param(url: str, page: int) -> str:
    parsed = urlparse(url)
    qs = parse_qs(parsed.query, keep_blank_values=True)
    qs["page"] = [str(page)]
    new_query = urlencode(qs, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def queue_discovered_asins(
    conn: Any,
    asins: list[str],
    default_media_type: str = "movie",
) -> int:
    """Insert newly discovered ASINs as stub titles if not already tracked."""
    existing_asins = {
        row[0]
        for row in conn.execute(
            "SELECT primary_asin FROM titles WHERE primary_asin != '' "
            "UNION SELECT asin FROM amazon_editions"
        ).fetchall()
    }
    added = 0
    for asin in asins:
        if asin in existing_asins:
            continue
        upsert_title(
            conn,
            {
                "id": f"amazon-{asin}",
                "tmdb_id": None,
                "media_type": default_media_type,
                "title_ja": f"取得待ち ({asin})",
                "title_en": "",
                "release_year": None,
                "genres": [],
                "vote_average": None,
                "overview": "",
                "backdrop_url": "",
                "primary_asin": asin,
            },
        )
        existing_asins.add(asin)
        added += 1
    conn.commit()
    return added


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Discover Amazon Prime Video Japan ASINs across categories.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite DB path")
    parser.add_argument("--url", action="append", default=[], help="Custom Amazon JP listing/search URL(s)")
    parser.add_argument("--pages-per-category", type=int, default=3, help="Pages to crawl per category")
    parser.add_argument("--playwright", action="store_true", help="Use Playwright Chromium")
    parser.add_argument("--min-delay", type=float, default=float(os.getenv("AMAZON_MIN_DELAY", "4.0")))
    parser.add_argument("--max-delay", type=float, default=float(os.getenv("AMAZON_MAX_DELAY", "8.0")))
    args = parser.parse_args()

    targets: list[tuple[str, str, str]] = (
        [(f"custom_{i + 1}", "movie", u) for i, u in enumerate(args.url)]
        if args.url
        else DEFAULT_CATEGORY_URLS
    )

    conn = get_connection(args.db)
    session = build_http_session()
    pw_ctx = None
    browser = None
    page = None

    if args.playwright:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("Playwright is not installed. Run: pip install playwright && playwright install chromium", file=sys.stderr)
            return 1
        pw_ctx = sync_playwright().start()
        browser = pw_ctx.chromium.launch(headless=True)
        context = browser.new_context(locale="ja-JP")
        page = context.new_page()

    total_new = 0
    try:
        for cat_name, media_type, base_url in targets:
            print(f"[Discover] Category: {cat_name}")
            for pg in range(1, args.pages_per_category + 1):
                url = with_page_param(base_url, pg)
                print(f"  - Page {pg}/{args.pages_per_category}: {url}")
                try:
                    html = fetch_html_playwright(url, page) if args.playwright else fetch_html_requests(url, session)
                    asins = extract_asins_from_listing_html(html)
                except BotCheckDetected as exc:
                    print(
                        f"\n[STOPPED] {exc}\n"
                        f"Discovered {total_new} new ASINs before pause. Re-run later to continue.",
                        file=sys.stderr,
                    )
                    record_scrape_status(conn, "discover_last_run", "bot_check_paused", f"added={total_new}")
                    return 2
                except requests.RequestException as exc:
                    print(f"    ! Request error: {exc}", file=sys.stderr)
                    break

                if not asins:
                    print("    -> No ASINs found on page, moving to next category.")
                    break

                added = queue_discovered_asins(conn, asins, default_media_type=media_type)
                total_new += added
                print(f"    -> Found {len(asins)} ASINs ({added} newly queued)")
                time.sleep(random.uniform(args.min_delay, args.max_delay))

        record_scrape_status(conn, "discover_last_run", "ok", f"added={total_new}")
        print(f"[Discover] Complete. Queued {total_new} new ASINs into {args.db}.")
        print("Next step: python3 scripts/fetch_amazon_specs.py --from-db --discover-seasons --limit 50")
        return 0
    finally:
        if browser:
            browser.close()
        if pw_ctx:
            pw_ctx.stop()
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
