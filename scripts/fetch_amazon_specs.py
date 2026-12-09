#!/usr/bin/env python3
"""Polite, resumable collector for Amazon Prime Video Japan titles & AV-spec badges.

Uses Amazon Japan's official `dv-web-page-hydration-data` JSON payload embedded in
`https://www.amazon.co.jp/gp/video/detail/<ASIN>/` (with legacy `text/template` and
DOM fallback) to extract authoritative metadata:
  - Canonical ASIN, series grouping (`parentTitle`), Japanese title, media type
  - Release year, genres, synopsis, IMDb rating, official Amazon artwork (`titleshot`)
  - Viewing tier (`prime`, `paid`, `partial`, `unknown`), access methods (`prime`, `rent`, `buy`, `channel`), channel name
  - Video flags: `UHD`, `HDR`, `Dolby Vision`
  - Audio flags: `Dolby Atmos`, `5.1ch`
  - Accessibility: `字幕`, `音声ガイド`
  - Sibling season ASINs (so per-season differences are grouped under one series entry)

Important:
    NEVER attempts to bypass CAPTCHAs or bot checks. If Amazon returns a bot-verification
    page, all progress is committed to SQLite and the script exits cleanly with code 2.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import random
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

from db import (
    DEFAULT_DB_PATH,
    get_connection,
    record_scrape_status,
    upsert_edition,
    upsert_title,
    utc_now_iso,
)

ASIN_RE = re.compile(r"(?:/dp/|/gp/video/detail/|/detail/)([A-Z0-9]{10})", re.I)
RAW_ASIN_RE = re.compile(r"^[A-Z0-9]{10}$", re.I)
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")

BOT_CHECK_MARKERS = (
    "errors/validateCaptcha",
    "opfcaptcha",
    "Type the characters you see in this image",
    "ロボットによるアクセスではないこと",
    "申し訳ありませんが、お客様がロボットでないことを確認",
)


class BotCheckDetected(RuntimeError):
    """Raised when Amazon presents a CAPTCHA or bot-verification gate."""


@dataclass
class ParsedAmazonSpec:
    asin: str
    canonical_asin: str = ""
    title: str = ""
    parent_title: str = ""
    media_type: str = "movie"
    release_year: int | None = None
    genres: list[str] = field(default_factory=list)
    overview: str = ""
    vote_average: float | None = None
    backdrop_url: str = ""
    label: str = "本編"
    viewing_tier: str = "unknown"
    access_methods: list[str] = field(default_factory=list)
    channel: str = ""
    video_formats: list[str] = field(default_factory=list)
    audio_formats: list[str] = field(default_factory=list)
    accessibility: list[str] = field(default_factory=list)
    sibling_seasons: list[tuple[str, str]] = field(default_factory=list)
    related_asins: list[str] = field(default_factory=list)
    amazon_url: str = ""

    def __post_init__(self) -> None:
        if not self.canonical_asin:
            self.canonical_asin = self.asin
        if not self.amazon_url:
            self.amazon_url = f"https://www.amazon.co.jp/gp/video/detail/{self.canonical_asin}/"


def extract_asin(url_or_asin: str) -> str | None:
    text = url_or_asin.strip()
    if RAW_ASIN_RE.match(text):
        return text.upper()
    m = ASIN_RE.search(text)
    return m.group(1).upper() if m else None


def extract_asins_from_listing_html(html: str) -> list[str]:
    """Extract unique Prime Video ASINs from an Amazon JP browse/search HTML page."""
    if is_bot_check(html):
        raise BotCheckDetected("Amazon returned a CAPTCHA / bot verification page.")
    seen: list[str] = []
    for m in ASIN_RE.finditer(html):
        asin = m.group(1).upper()
        if asin not in seen:
            seen.append(asin)
    return seen


def is_bot_check(html: str) -> bool:
    lower = html.lower()
    return any(marker.lower() in lower for marker in BOT_CHECK_MARKERS)


def _add_unique(items: list[str], value: str) -> None:
    cleaned = value.strip()
    if cleaned and cleaned not in items:
        items.append(cleaned)


def _walk_json(obj: Any):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk_json(v)
    elif isinstance(obj, list):
        for elem in obj:
            yield from _walk_json(elem)


def _parse_badge_token(
    token: str,
    video_formats: list[str],
    audio_formats: list[str],
    accessibility: list[str],
) -> None:
    norm = re.sub(r"\s+", " ", token).strip().lower()
    if not norm:
        return
    if any(k in norm for k in ("uhd", "4k", "ultra hd")):
        _add_unique(video_formats, "UHD")
    if "dolby vision" in norm or "dolbyvision" in norm or "dolby_vision" in norm:
        _add_unique(video_formats, "Dolby Vision")
    if "hdr" in norm:
        _add_unique(video_formats, "HDR")
    if "dolby atmos" in norm or "dolbyatmos" in norm or "dolby_atmos" in norm or "atmos" in norm:
        _add_unique(audio_formats, "Dolby Atmos")
    if any(k in norm for k in ("5.1", "5_1", "surround", "サラウンド")):
        _add_unique(audio_formats, "5.1ch")
    if any(k in norm for k in ("字幕", "closed caption", "subtitles", "cc")):
        if norm in ("cc", "字幕", "subtitles", "closed captions", "closed caption") or "字幕" in norm:
            _add_unique(accessibility, "字幕")
    if any(k in norm for k in ("音声ガイド", "audio description", "audiodescription", "音声の説明")) or norm == "ad":
        _add_unique(accessibility, "音声ガイド")


def _parse_hydration_json(data: dict[str, Any], asin: str) -> ParsedAmazonSpec | None:
    """Parse Amazon Japan Prime Video's `dv-web-page-hydration-data` JSON."""
    body = data.get("init", {}).get("preparations", {}).get("body", {})
    atf = body.get("atf", {}).get("state", {})
    if not isinstance(atf, dict):
        return None

    pid = str(atf.get("pageTitleId") or asin).upper()
    header_detail = (atf.get("detail") or {}).get("headerDetail") or {}
    hd = header_detail.get(pid)
    if not isinstance(hd, dict):
        # Fallback to first entry in headerDetail
        for k, v in header_detail.items():
            if isinstance(v, dict):
                pid = str(k).upper()
                hd = v
                break
    if not isinstance(hd, dict):
        return None

    spec = ParsedAmazonSpec(asin=asin.upper(), canonical_asin=pid)
    spec.title = str(hd.get("title") or "").strip()
    spec.parent_title = str(hd.get("parentTitle") or "").strip()
    title_type = str(hd.get("titleType") or "").lower()
    if title_type in ("season", "tv", "series", "episode"):
        spec.media_type = "series"
    else:
        spec.media_type = "movie"

    season_num = hd.get("seasonNumber")
    if isinstance(season_num, int):
        spec.media_type = "series"
        spec.label = f"シーズン{season_num}"
    elif spec.media_type == "series":
        spec.label = "シーズン1"

    ry = hd.get("releaseYear")
    if isinstance(ry, int) and 1900 <= ry <= 2100:
        spec.release_year = ry

    spec.overview = str(hd.get("synopsis") or "").strip()

    for g in hd.get("genres") or []:
        if isinstance(g, dict) and isinstance(g.get("text"), str):
            _add_unique(spec.genres, g["text"])
        elif isinstance(g, str):
            _add_unique(spec.genres, g)

    # Official Amazon artwork (titleshot -> heroshot -> covershot -> packshot)
    images = hd.get("images") or {}
    if isinstance(images, dict):
        for img_key in ("titleshot", "heroshot", "covershot", "packshot"):
            val = images.get(img_key)
            if isinstance(val, str) and val.startswith("http"):
                spec.backdrop_url = val
                break

    # IMDb rating
    imdb_info = (atf.get("imdb") or {}).get(pid) or {}
    if isinstance(imdb_info, dict):
        score = imdb_info.get("score")
        if isinstance(score, (int, float)) and score > 0:
            spec.vote_average = round(float(score), 1)

    # Authoritative video / audio / accessibility booleans
    if hd.get("isUhd") is True:
        _add_unique(spec.video_formats, "UHD")
    if hd.get("isHdr") is True or hd.get("isHdr10Plus") is True:
        _add_unique(spec.video_formats, "HDR")
    if hd.get("isDolbyVision") is True:
        _add_unique(spec.video_formats, "Dolby Vision")
    if hd.get("isDolbyAtmos") is True:
        _add_unique(spec.audio_formats, "Dolby Atmos")
    if hd.get("isDolby51") is True:
        _add_unique(spec.audio_formats, "5.1ch")
    if hd.get("isClosedCaption") is True:
        _add_unique(spec.accessibility, "字幕")
    if hd.get("isAd") is True:
        _add_unique(spec.accessibility, "音声ガイド")

    # Viewing tier / access methods from isPrime + action.atf[pid]
    if hd.get("isPrime") is True:
        _add_unique(spec.access_methods, "prime")

    act = ((atf.get("action") or {}).get("atf") or {}).get(pid) or {}
    if isinstance(act, dict):
        msgs = act.get("messages") or {}
        provider_logo = msgs.get("providerLogo") or {}
        provider_alt = str(provider_logo.get("altText") or "").strip()
        focus_str = str(((msgs.get("focusMessage") or {}).get("dvMessage") or {}).get("string") or "")

        if provider_alt.lower() == "prime" or "プライム" in focus_str or "無料で観る" in focus_str:
            _add_unique(spec.access_methods, "prime")
        elif provider_alt:
            _add_unique(spec.access_methods, "channel")
            spec.channel = provider_alt

        # Inspect primaryActions & secondaryActions for rent/buy/channel offers
        for action_list_key in ("primaryActions", "secondaryActions"):
            for btn in act.get(action_list_key) or []:
                if not isinstance(btn, dict):
                    continue
                blob = json.dumps(btn, ensure_ascii=False)
                if any(k in blob for k in ("signup_prime", "プライムに登録", "Primeで観る", "プライム会員特典")):
                    _add_unique(spec.access_methods, "prime")
                if any(k in blob for k in ("レンタル", '"RENT"', "rent_")):
                    _add_unique(spec.access_methods, "rent")
                if any(k in blob for k in ("購入", '"BUY"', "buy_")):
                    _add_unique(spec.access_methods, "buy")
                if any(k in blob for k in ("チャンネル", "無料体験", "signup_channel", "SUBSCRIPTION")):
                    if "プライム" not in blob:
                        _add_unique(spec.access_methods, "channel")

    # Sibling seasons
    seasons_map = atf.get("seasons") or {}
    season_list = seasons_map.get(pid) if isinstance(seasons_map, dict) else []
    if isinstance(season_list, list):
        for s in season_list:
            if not isinstance(s, dict):
                continue
            s_asin = extract_asin(str(s.get("seasonId") or s.get("seasonLink") or ""))
            s_label = str(s.get("displayName") or "").strip()
            if not s_label and isinstance(s.get("sequenceNumber"), int):
                s_label = f"シーズン{s['sequenceNumber']}"
            if s_asin and s_label:
                spec.media_type = "series"
                pair = (s_asin, s_label)
                if pair not in spec.sibling_seasons:
                    spec.sibling_seasons.append(pair)

    return spec


def parse_amazon_detail_html(html: str, asin: str) -> ParsedAmazonSpec:
    """Parse title metadata, AV badges, viewing tier, and sibling seasons from Amazon JP HTML."""
    if is_bot_check(html):
        raise BotCheckDetected("Amazon returned a CAPTCHA / bot verification page.")

    soup = BeautifulSoup(html, "lxml")

    # 1) Primary parser: official `dv-web-page-hydration-data` JSON
    hydration_sc = soup.find("script", id="dv-web-page-hydration-data")
    if hydration_sc and hydration_sc.string:
        try:
            hdata = json.loads(hydration_sc.string)
            spec = _parse_hydration_json(hdata, asin)
            if spec is not None:
                related = sorted(set(re.findall(r"/gp/video/detail/(B0[A-Z0-9]{8})", hydration_sc.string)))
                spec.related_asins = [a for a in related if a != spec.canonical_asin]
                _finalize_spec(spec)
                return spec
        except json.JSONDecodeError:
            pass

    # 2) Legacy fallback parser (`text/template` + DOM selectors)
    spec = ParsedAmazonSpec(asin=asin.upper())

    h1 = soup.select_one('[data-automation-id="title"], h1')
    if h1:
        spec.title = h1.get_text(" ", strip=True)
    if not spec.title and soup.title:
        t = soup.title.get_text(" ", strip=True)
        t = re.sub(r"^Amazon\.co\.jp:\s*", "", t)
        t = re.sub(r"を観る\s*\|\s*Prime Video.*$", "", t)
        spec.title = t.strip()

    synopsis_el = soup.select_one('[data-automation-id="synopsis"], [data-testid="synopsis"]')
    if synopsis_el:
        spec.overview = synopsis_el.get_text(" ", strip=True)

    year_el = soup.select_one('[data-automation-id="release-year-badge"], [data-testid="release-year"]')
    if year_el:
        m_y = YEAR_RE.search(year_el.get_text(" ", strip=True))
        if m_y:
            spec.release_year = int(m_y.group(1))

    for g_el in soup.select('[data-testid="genre-texts"] a, [data-automation-id="genre-links"] a, [data-testid="dv-node-dp-genres"] a'):
        _add_unique(spec.genres, g_el.get_text(" ", strip=True))

    for script in soup.find_all("script", attrs={"type": "text/template"}):
        raw = (script.string or "").strip()
        if not raw.startswith("{"):
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue

        for node in _walk_json(data):
            if node.get("titleId") == spec.asin:
                if not spec.title and isinstance(node.get("title"), str):
                    spec.title = node["title"].strip()
                if not spec.overview and isinstance(node.get("synopsis"), str):
                    spec.overview = node["synopsis"].strip()
                if spec.release_year is None and isinstance(node.get("releaseYear"), int):
                    spec.release_year = node["releaseYear"]
                if isinstance(node.get("genres"), list):
                    for g in node["genres"]:
                        if isinstance(g, str):
                            _add_unique(spec.genres, g)
                        elif isinstance(g, dict) and isinstance(g.get("text"), str):
                            _add_unique(spec.genres, g["text"])
                title_type = str(node.get("titleType") or "").lower()
                if title_type in ("season", "tv", "series"):
                    spec.media_type = "series"

            for key in ("badges", "entityBadges", "audioQuality", "videoQuality", "metadataBadges"):
                val = node.get(key)
                if isinstance(val, list):
                    for entry in val:
                        if isinstance(entry, str):
                            _parse_badge_token(entry, spec.video_formats, spec.audio_formats, spec.accessibility)
                        elif isinstance(entry, dict):
                            for field_name in ("id", "type", "label", "tooltip", "ariaLabel", "displayText"):
                                if isinstance(entry.get(field_name), str):
                                    _parse_badge_token(
                                        entry[field_name],
                                        spec.video_formats,
                                        spec.audio_formats,
                                        spec.accessibility,
                                    )
                elif isinstance(val, dict):
                    for k, v in val.items():
                        if v is True:
                            _parse_badge_token(k, spec.video_formats, spec.audio_formats, spec.accessibility)

            if node.get("isPrime") is True or node.get("entitlementType") == "PRIME":
                _add_unique(spec.access_methods, "prime")
            if node.get("isUhd") is True:
                _add_unique(spec.video_formats, "UHD")
            if node.get("isHdr") is True:
                _add_unique(spec.video_formats, "HDR")
            if node.get("isDolbyVision") is True:
                _add_unique(spec.video_formats, "Dolby Vision")
            if node.get("isDolbyAtmos") is True:
                _add_unique(spec.audio_formats, "Dolby Atmos")
            if node.get("isDolby51") is True or node.get("isSurround") is True or node.get("has51Audio") is True:
                _add_unique(spec.audio_formats, "5.1ch")

            season_num = node.get("seasonNumber")
            if isinstance(season_num, int) and node.get("titleId") == spec.asin:
                spec.label = f"シーズン{season_num}"
                spec.media_type = "series"

            seasons = node.get("seasons") or node.get("seasonSelector")
            if isinstance(seasons, list):
                for s in seasons:
                    if not isinstance(s, dict):
                        continue
                    s_asin = extract_asin(str(s.get("asin") or s.get("titleId") or s.get("seasonLink") or ""))
                    s_label = str(s.get("displayText") or s.get("label") or "")
                    if not s_label and isinstance(s.get("seasonNumber"), int):
                        s_label = f"シーズン{s['seasonNumber']}"
                    if s_asin and s_label:
                        spec.media_type = "series"
                        pair = (s_asin, s_label)
                        if pair not in spec.sibling_seasons:
                            spec.sibling_seasons.append(pair)

    badge_selectors = (
        '[data-automation-id*="badge"]',
        '[data-testid*="badge"]',
        'span[aria-label]',
        'svg[aria-label]',
        '.dv-node-dp-badges span',
    )
    for sel in badge_selectors:
        for el in soup.select(sel):
            text = " ".join(
                part
                for part in (
                    el.get_text(" ", strip=True),
                    str(el.get("aria-label") or ""),
                    str(el.get("title") or ""),
                    str(el.get("data-automation-id") or ""),
                )
                if part
            )
            _parse_badge_token(text, spec.video_formats, spec.audio_formats, spec.accessibility)

    offer_region = soup.select_one(
        '[data-automation-id="atf-entitlement-message"], '
        '[data-automation-id="buybox"], '
        '[data-testid="buybox"], '
        'main'
    )
    offer_text = offer_region.get_text(" ", strip=True) if offer_region else soup.get_text(" ", strip=True)

    if any(k in offer_text for k in ("プライム会員特典", "Primeに含まれています", "Primeで観る", "Primeで視聴", "見放題")):
        _add_unique(spec.access_methods, "prime")
    if any(k in offer_text for k in ("レンタル", "をレンタル")):
        _add_unique(spec.access_methods, "rent")
    if any(k in offer_text for k in ("購入", "を購入")):
        _add_unique(spec.access_methods, "buy")
    if any(k in offer_text for k in ("チャンネル", "無料体験を始める", "サブスクリプションに登録")):
        _add_unique(spec.access_methods, "channel")

    for a in soup.select('a[href*="/gp/video/detail/"]'):
        link_text = a.get_text(" ", strip=True)
        if re.search(r"(シーズン\s*\d+|Season\s*\d+)", link_text, re.I):
            s_asin = extract_asin(str(a.get("href") or ""))
            if s_asin:
                spec.media_type = "series"
                pair = (s_asin, link_text)
                if pair not in spec.sibling_seasons:
                    spec.sibling_seasons.append(pair)

    _finalize_spec(spec)
    return spec


def _finalize_spec(spec: ParsedAmazonSpec) -> None:
    has_prime = "prime" in spec.access_methods
    has_paid = any(m in spec.access_methods for m in ("rent", "buy", "channel"))
    if has_prime:
        spec.viewing_tier = "prime"
    elif has_paid:
        spec.viewing_tier = "paid"
    else:
        spec.viewing_tier = "unknown"

    video_order = ["UHD", "HDR", "Dolby Vision"]
    audio_order = ["Dolby Atmos", "5.1ch"]
    access_order = ["字幕", "音声ガイド"]
    spec.video_formats = [v for v in video_order if v in spec.video_formats]
    spec.audio_formats = [a for a in audio_order if a in spec.audio_formats]
    spec.accessibility = [x for x in access_order if x in spec.accessibility]


def compute_canonical_title_id(spec: ParsedAmazonSpec, fallback_id: str) -> str:
    """Group multiple seasons of the same series under one stable title_id."""
    if spec.media_type == "series" and spec.parent_title:
        digest = hashlib.sha1(spec.parent_title.strip().lower().encode("utf-8")).hexdigest()[:12]
        return f"amz-series-{digest}"
    if fallback_id and not fallback_id.startswith("amazon-"):
        return fallback_id
    return f"amz-{spec.canonical_asin}"


def fetch_html_requests(url: str, session: requests.Session) -> str:
    resp = session.get(url, timeout=25)
    resp.raise_for_status()
    return resp.text


def fetch_html_playwright(url: str, page: Any) -> str:
    page.goto(url, wait_until="domcontentloaded", timeout=35000)
    page.wait_for_timeout(1500)
    return page.content()


def build_http_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "ja-JP,ja;q=0.9,en-US;q=0.5",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
    )
    return session


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Collect Amazon Prime Video JP titles & audio/video specs.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite DB path")
    parser.add_argument("--asin", action="append", default=[], help="Specific ASIN or Amazon URL to inspect")
    parser.add_argument("--asin-file", type=Path, help="Text file with one ASIN or Amazon URL per line")
    parser.add_argument("--title-id", default="", help="Optional existing title_id when using --asin")
    parser.add_argument("--from-db", action="store_true", help="Fetch queued stubs & refresh stale editions in SQLite")
    parser.add_argument("--stale-days", type=int, default=7, help="Skip editions checked within N days")
    parser.add_argument("--limit", type=int, default=50, help="Max ASINs to fetch in one run")
    parser.add_argument("--discover-seasons", action="store_true", help="Also fetch sibling season ASINs")
    parser.add_argument(
        "--discover-related",
        action="store_true",
        help="Expand catalog graph by queuing related Prime Video ASINs found inside hydration JSON",
    )
    parser.add_argument(
        "--seed-from-existing",
        action="store_true",
        help="When combined with --discover-related, start BFS from existing high-spec titles if no unfetched stubs remain",
    )
    parser.add_argument("--workers", type=int, default=3, help="Concurrent HTTP workers (ignored with --playwright)")
    parser.add_argument("--playwright", action="store_true", help="Use Playwright Chromium instead of requests")
    parser.add_argument("--min-delay", type=float, default=float(os.getenv("AMAZON_MIN_DELAY", "0.6")))
    parser.add_argument("--max-delay", type=float, default=float(os.getenv("AMAZON_MAX_DELAY", "1.4")))
    args = parser.parse_args()

    conn = get_connection(args.db)
    known_edition_asins: set[str] = {
        r[0] for r in conn.execute("SELECT asin FROM amazon_editions UNION SELECT asin FROM fetched_asins").fetchall()
    }
    known_stub_asins: set[str] = {
        r[0] for r in conn.execute("SELECT primary_asin FROM titles WHERE primary_asin != ''").fetchall()
    }
    queue: list[tuple[str, str, str]] = []  # (title_id, asin, default_label)

    raw_inputs = list(args.asin)
    if args.asin_file and args.asin_file.exists():
        for line in args.asin_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                raw_inputs.append(line)

    for raw in raw_inputs:
        asin = extract_asin(raw)
        if not asin:
            continue
        tid = args.title_id or f"amazon-{asin}"
        queue.append((tid, asin, "本編"))

    if args.from_db:
        # 1) Prioritize unfetched queued stubs first (excluding already-fetched alias ASINs)
        stub_rows = conn.execute(
            """
            SELECT id, primary_asin FROM titles
            WHERE primary_asin != ''
              AND primary_asin NOT IN (SELECT asin FROM amazon_editions)
              AND primary_asin NOT IN (SELECT asin FROM fetched_asins)
            LIMIT ?
            """,
            (args.limit,),
        ).fetchall()
        for r in stub_rows:
            queue.append((r["id"], r["primary_asin"], "本編"))

        # 2) Then refresh stale editions if capacity remains
        if len(queue) < args.limit:
            remaining = args.limit - len(queue)
            cutoff = (datetime.now(timezone.utc) - timedelta(days=args.stale_days)).strftime("%Y-%m-%d")
            rows = conn.execute(
                """
                SELECT title_id, asin, label FROM amazon_editions
                WHERE last_checked < ?
                ORDER BY last_checked ASC
                LIMIT ?
                """,
                (cutoff, remaining),
            ).fetchall()
            for r in rows:
                queue.append((r["title_id"], r["asin"], r["label"]))

        # 3) Optionally seed BFS from existing UHD/Atmos/Prime titles to discover their related titles
        if not queue and args.discover_related and args.seed_from_existing:
            seed_rows = conn.execute(
                """
                SELECT title_id, asin, label FROM amazon_editions
                ORDER BY
                    CASE WHEN audio_formats_json LIKE '%Dolby Atmos%' THEN 0
                         WHEN video_formats_json LIKE '%Dolby Vision%' THEN 1
                         WHEN video_formats_json LIKE '%UHD%' THEN 2
                         WHEN viewing_tier = 'prime' THEN 3
                         ELSE 4 END,
                    asin ASC
                LIMIT 120
                """
            ).fetchall()
            for r in seed_rows:
                queue.append((r["title_id"], r["asin"], r["label"]))

    if not queue:
        print("No ASINs queued. Pass --asin <ASIN>, --asin-file <file>, or --from-db.")
        return 0

    stop_event = threading.Event()
    bot_error: list[str] = []
    seen_asins: set[str] = set()
    processed = 0
    failed = 0
    related_queued = 0

    def _save_spec(orig_title_id: str, orig_asin: str, default_label: str, spec: ParsedAmazonSpec) -> None:
        nonlocal processed, related_queued
        if "お試し見放題" in (spec.title or "") and spec.viewing_tier == "unknown":
            spec.viewing_tier = "partial"
            _add_unique(spec.access_methods, "prime")

        target_tid = compute_canonical_title_id(spec, orig_title_id)
        display_title = spec.parent_title if (spec.media_type == "series" and spec.parent_title) else spec.title
        if not display_title:
            display_title = f"Prime Video ({spec.canonical_asin})"

        # Clean up temporary stub row if canonical id differs
        if orig_title_id != target_tid and orig_title_id.startswith("amazon-"):
            conn.execute("DELETE FROM titles WHERE id = ? AND title_ja LIKE '取得待ち (%'", (orig_title_id,))

        upsert_title(
            conn,
            {
                "id": target_tid,
                "tmdb_id": None,
                "media_type": spec.media_type,
                "title_ja": display_title,
                "title_en": "",
                "release_year": spec.release_year,
                "genres": spec.genres,
                "vote_average": spec.vote_average,
                "overview": spec.overview,
                "backdrop_url": spec.backdrop_url,
                "primary_asin": spec.canonical_asin,
            },
        )

        label = spec.label if spec.label != "本編" else default_label
        upsert_edition(
            conn,
            {
                "asin": spec.canonical_asin,
                "title_id": target_tid,
                "label": label,
                "viewing_tier": spec.viewing_tier,
                "access_methods": spec.access_methods,
                "channel": spec.channel,
                "video_formats": spec.video_formats,
                "audio_formats": spec.audio_formats,
                "accessibility": spec.accessibility,
                "amazon_url": spec.amazon_url,
                "last_checked": utc_now_iso()[:10],
            },
        )
        now_ts = utc_now_iso()
        conn.execute(
            "INSERT OR REPLACE INTO fetched_asins (asin, canonical_asin, fetched_at) VALUES (?, ?, ?)",
            (orig_asin, spec.canonical_asin, now_ts),
        )
        conn.execute(
            "INSERT OR REPLACE INTO fetched_asins (asin, canonical_asin, fetched_at) VALUES (?, ?, ?)",
            (spec.canonical_asin, spec.canonical_asin, now_ts),
        )
        known_edition_asins.add(orig_asin)
        known_edition_asins.add(spec.canonical_asin)
        known_stub_asins.add(spec.canonical_asin)

        # If the discovered alias ASIN differed from canonical ASIN, remove the alias stub so it isn't re-queued
        if orig_asin != spec.canonical_asin:
            conn.execute("DELETE FROM titles WHERE primary_asin = ? AND title_ja LIKE '取得待ち (%'", (orig_asin,))

        processed += 1

        if args.discover_seasons:
            for s_asin, s_label in spec.sibling_seasons:
                if s_asin not in seen_asins and s_asin not in known_edition_asins:
                    queue.append((target_tid, s_asin, s_label))

        if args.discover_related and spec.related_asins:
            for r_asin in spec.related_asins:
                if r_asin in known_edition_asins or r_asin in known_stub_asins or r_asin in seen_asins:
                    continue
                known_stub_asins.add(r_asin)
                upsert_title(
                    conn,
                    {
                        "id": f"amazon-{r_asin}",
                        "tmdb_id": None,
                        "media_type": "movie",
                        "title_ja": f"取得待ち ({r_asin})",
                        "title_en": "",
                        "release_year": None,
                        "genres": [],
                        "vote_average": None,
                        "overview": "",
                        "backdrop_url": "",
                        "primary_asin": r_asin,
                    },
                )
                queue.append((f"amazon-{r_asin}", r_asin, "本編"))
                related_queued += 1

    def _worker_fetch(item: tuple[str, str, str]) -> tuple[tuple[str, str, str], ParsedAmazonSpec | None, str | None]:
        if stop_event.is_set():
            return item, None, "stopped"
        _, asin, _ = item
        url = f"https://www.amazon.co.jp/gp/video/detail/{asin}/"
        sess = build_http_session()
        try:
            time.sleep(random.uniform(args.min_delay, args.max_delay))
            html = fetch_html_requests(url, sess)
            spec = parse_amazon_detail_html(html, asin)
            return item, spec, None
        except BotCheckDetected as exc:
            stop_event.set()
            return item, None, f"BOT_CHECK:{exc}"
        except requests.RequestException as exc:
            return item, None, f"HTTP:{exc}"
        finally:
            sess.close()

    try:
        if args.playwright:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_context(locale="ja-JP").new_page()
                while queue and processed < args.limit:
                    item = queue.pop(0)
                    tid, asin, default_label = item
                    if asin in seen_asins:
                        continue
                    seen_asins.add(asin)
                    url = f"https://www.amazon.co.jp/gp/video/detail/{asin}/"
                    try:
                        html = fetch_html_playwright(url, page)
                        spec = parse_amazon_detail_html(html, asin)
                        _save_spec(tid, asin, default_label, spec)
                        conn.commit()
                    except BotCheckDetected as exc:
                        bot_error.append(str(exc))
                        break
                    except Exception as exc:
                        failed += 1
                        print(f"  ! Failed {asin}: {exc}", file=sys.stderr)
                    time.sleep(random.uniform(args.min_delay, args.max_delay))
                browser.close()
        else:
            workers = max(1, min(args.workers, 8))
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                while queue and processed < args.limit and not stop_event.is_set():
                    batch: list[tuple[str, str, str]] = []
                    while queue and len(batch) < workers * 4 and (processed + len(batch)) < args.limit:
                        item = queue.pop(0)
                        if item[1] in seen_asins:
                            continue
                        seen_asins.add(item[1])
                        batch.append(item)
                    if not batch:
                        break

                    for item, spec, err in pool.map(_worker_fetch, batch):
                        tid, asin, default_label = item
                        if err and err.startswith("BOT_CHECK:"):
                            bot_error.append(err)
                            continue
                        if err or spec is None:
                            failed += 1
                            # Clean dead stub (404 / unavailable) so it doesn't stall future runs
                            if err and "404" in err:
                                conn.execute("DELETE FROM titles WHERE primary_asin = ? AND title_ja LIKE '取得待ち (%'", (asin,))
                            continue
                        _save_spec(tid, asin, default_label, spec)
                        if processed % 25 == 0:
                            print(
                                f"  [{processed}/{args.limit}] {spec.parent_title or spec.title} "
                                f"| tier={spec.viewing_tier} video={spec.video_formats} audio={spec.audio_formats}",
                                flush=True,
                            )
                    conn.commit()

        if bot_error:
            record_scrape_status(conn, "amazon_last_run", "bot_check_paused", f"processed={processed}, failed={failed}")
            print(f"\n[STOPPED] {bot_error[0]} (saved {processed} items).", file=sys.stderr)
            return 2

        record_scrape_status(conn, "amazon_last_run", "ok", f"processed={processed}, failed={failed}")
        print(f"[Amazon] Done. Updated {processed} edition(s) (skipped/failed={failed}).")
        return 0
    finally:
        conn.commit()
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
