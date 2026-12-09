#!/usr/bin/env python3
"""Discover streaming Amazon Prime Video Japan ASINs across browse categories & genres.

Crawls Amazon Japan Prime Video browse/search pages across major genres, media types,
sort orders, and format keywords (Prime見放題, 映画, TV番組, アニメ, ドキュメンタリー,
アクション, SF, ファンタジー, コメディ, ドラマ, ホラー, サスペンス, ロマンス, キッズ,
4K UHD, Dolby Vision, Dolby Atmos, レンタル/購入等) to build a broad Japan Prime Video
ASIN queue in SQLite.

Usage:
    python3 scripts/discover_amazon_jp.py --pages-per-category 10
    python3 scripts/discover_amazon_jp.py --pages-per-category 15 --workers 4
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import random
import sys
import threading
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

# Broad Amazon Japan Prime Video search/browse matrix (Prime見放題 + 全配信 + 高画質/高音質)
DEFAULT_CATEGORY_URLS: list[tuple[str, str, str]] = [
    # Core Prime Video Japan sorts (All / Movies / TV / Anime)
    ("prime_all_popular", "movie", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cp_n_ways_to_watch%3A3746330051&s=popularity-rank"),
    ("prime_all_newest", "movie", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cp_n_ways_to_watch%3A3746330051&s=date-desc-rank"),
    ("prime_all_review", "movie", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cp_n_ways_to_watch%3A3746330051&s=review-rank"),
    ("prime_movies_popular", "movie", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478403051%2Cp_n_ways_to_watch%3A3746330051&s=popularity-rank"),
    ("prime_movies_newest", "movie", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478403051%2Cp_n_ways_to_watch%3A3746330051&s=date-desc-rank"),
    ("prime_movies_review", "movie", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478403051%2Cp_n_ways_to_watch%3A3746330051&s=review-rank"),
    ("prime_tv_popular", "series", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478404051%2Cp_n_ways_to_watch%3A3746330051&s=popularity-rank"),
    ("prime_tv_newest", "series", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478404051%2Cp_n_ways_to_watch%3A3746330051&s=date-desc-rank"),
    ("prime_tv_review", "series", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478404051%2Cp_n_ways_to_watch%3A3746330051&s=review-rank"),
    ("prime_anime_popular", "series", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478407051%2Cp_n_ways_to_watch%3A3746330051&s=popularity-rank"),
    ("prime_anime_newest", "series", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478407051%2Cp_n_ways_to_watch%3A3746330051&s=date-desc-rank"),
    # Rent / Buy & All Instant Video
    ("all_popular", "movie", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051&s=popularity-rank"),
    ("all_newest", "movie", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051&s=date-desc-rank"),
    ("all_movies_popular", "movie", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478403051&s=popularity-rank"),
    ("all_tv_popular", "series", "https://www.amazon.co.jp/s?i=instant-video&rh=n%3A2351649051%2Cn%3A2478404051&s=popularity-rank"),
    # Genre-sliced queries to expand coverage beyond Amazon's per-query page cap
    ("kw_action", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=%E3%82%A2%E3%82%AF%E3%82%B7%E3%83%A7%E3%83%B3&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_sf", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=SF&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_drama", "series", "https://www.amazon.co.jp/s?i=instant-video&k=%E3%83%89%E3%83%A9%E3%83%9E&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_comedy", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=%E3%82%B3%E3%83%A1%E3%83%87%E3%82%A3&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_horror", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=%E3%83%9B%E3%83%A9%E3%83%BC&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_suspense", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=%E3%82%B5%E3%82%B9%E3%83%9A%E3%83%B3%E3%82%B9&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_fantasy", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=%E3%83%95%E3%82%A1%E3%83%B3%E3%82%BF%E3%82%B8%E3%83%BC&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_romance", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=%E3%83%A9%E3%83%96%E3%82%B9%E3%83%88%E3%83%BC%E3%83%AA%E3%83%BC&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_documentary", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%82%BF%E3%83%AA%E3%83%BC&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_anime", "series", "https://www.amazon.co.jp/s?i=instant-video&k=%E3%82%A2%E3%83%8B%E3%83%A1&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_kids", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=%E3%82%AD%E3%83%83%E3%82%BA&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_music", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=%E9%9F%B3%E6%A5%BD&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_japanese_movie", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=%E9%82%A6%E7%94%BB&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_foreign_movie", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=%E6%B4%8B%E7%94%BB&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_korean_drama", "series", "https://www.amazon.co.jp/s?i=instant-video&k=%E9%9F%93%E5%9B%BD%E3%83%89%E3%83%A9%E3%83%9E&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_amazon_original", "series", "https://www.amazon.co.jp/s?i=instant-video&k=Amazon+Original&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_4k_uhd", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=4K+UHD"),
    ("kw_dolby_atmos", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=Dolby+Atmos"),
    ("kw_dolby_vision", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=Dolby+Vision"),
    # Year slices (2020–2026) to capture recent releases broadly
    ("kw_2026", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=2026&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_2025", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=2025&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_2024", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=2024&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_2023", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=2023&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_2022", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=2022&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_2021", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=2021&rh=p_n_ways_to_watch%3A3746330051"),
    ("kw_2020", "movie", "https://www.amazon.co.jp/s?i=instant-video&k=2020&rh=p_n_ways_to_watch%3A3746330051"),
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
    parser.add_argument("--pages-per-category", type=int, default=5, help="Pages to crawl per category")
    parser.add_argument("--workers", type=int, default=3, help="Concurrent category workers")
    parser.add_argument("--playwright", action="store_true", help="Use Playwright Chromium")
    parser.add_argument("--min-delay", type=float, default=float(os.getenv("AMAZON_MIN_DELAY", "0.8")))
    parser.add_argument("--max-delay", type=float, default=float(os.getenv("AMAZON_MAX_DELAY", "1.6")))
    args = parser.parse_args()

    targets: list[tuple[str, str, str]] = (
        [(f"custom_{i + 1}", "movie", u) for i, u in enumerate(args.url)]
        if args.url
        else DEFAULT_CATEGORY_URLS
    )

    conn = get_connection(args.db)
    stop_event = threading.Event()
    bot_hit = False
    total_new = 0

    def crawl_category(target: tuple[str, str, str]) -> tuple[str, str, list[str], bool]:
        cat_name, media_type, base_url = target
        sess = build_http_session()
        found: list[str] = []
        hit_bot = False
        try:
            for pg in range(1, args.pages_per_category + 1):
                if stop_event.is_set():
                    break
                url = with_page_param(base_url, pg)
                try:
                    time.sleep(random.uniform(args.min_delay, args.max_delay))
                    html = fetch_html_requests(url, sess)
                    asins = extract_asins_from_listing_html(html)
                except BotCheckDetected:
                    stop_event.set()
                    hit_bot = True
                    break
                except requests.RequestException:
                    break
                if not asins:
                    break
                for a in asins:
                    if a not in found:
                        found.append(a)
        finally:
            sess.close()
        return cat_name, media_type, found, hit_bot

    try:
        if args.playwright:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_context(locale="ja-JP").new_page()
                for cat_name, media_type, base_url in targets:
                    if bot_hit:
                        break
                    for pg in range(1, args.pages_per_category + 1):
                        url = with_page_param(base_url, pg)
                        try:
                            html = fetch_html_playwright(url, page)
                            asins = extract_asins_from_listing_html(html)
                        except BotCheckDetected:
                            bot_hit = True
                            break
                        if not asins:
                            break
                        total_new += queue_discovered_asins(conn, asins, default_media_type=media_type)
                        time.sleep(random.uniform(args.min_delay, args.max_delay))
                browser.close()
        else:
            workers = max(1, min(args.workers, 6))
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                for cat_name, media_type, asins, hit_bot in pool.map(crawl_category, targets):
                    if hit_bot:
                        bot_hit = True
                    if asins:
                        added = queue_discovered_asins(conn, asins, default_media_type=media_type)
                        total_new += added
                        print(f"  [Discover] {cat_name}: {len(asins)} found ({added} new, total_new={total_new})", flush=True)

        if bot_hit:
            record_scrape_status(conn, "discover_last_run", "bot_check_paused", f"added={total_new}")
            print(f"\n[STOPPED] Bot check detected after queuing {total_new} new ASINs.", file=sys.stderr)
            return 2

        record_scrape_status(conn, "discover_last_run", "ok", f"added={total_new}")
        print(f"[Discover] Complete. Queued {total_new} new ASINs into {args.db}.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
