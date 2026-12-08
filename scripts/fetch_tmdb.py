#!/usr/bin/env python3
"""Fetch Amazon Prime Video Japan catalog candidates from TMDB API v3.

Usage:
    python scripts/fetch_tmdb.py --max-pages 20
    python scripts/fetch_tmdb.py --media-type movie --providers 9 --max-pages 50

Notes:
    - Provider IDs for Japan (watch_region=JP):
        9  = Amazon Prime Video (subscription / 見放題)
        10 = Amazon Video (rent / buy)
    - TMDB free API is intended for non-commercial use. For ad-supported or
      commercial websites, contact sales@themoviedb.org or use import_csv.py
      with your own metadata.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

from db import DEFAULT_DB_PATH, get_connection, record_scrape_status, upsert_title, utc_now_iso

TMDB_API_BASE = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w780"


class TmdbClient:
    def __init__(self, access_token: str, delay: float = 0.25) -> None:
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            }
        )

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{TMDB_API_BASE}{path}"
        for attempt in range(5):
            resp = self.session.get(url, params=params, timeout=20)
            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After", "2"))
                wait = max(retry_after, 1.5 * (attempt + 1))
                print(f"[TMDB] 429 rate-limited, sleeping {wait:.1f}s...", file=sys.stderr)
                time.sleep(wait)
                continue
            resp.raise_for_status()
            time.sleep(self.delay)
            return resp.json()
        raise RuntimeError(f"TMDB request repeatedly rate-limited: {path}")

    def fetch_genre_map(self, kind: str) -> dict[int, str]:
        data = self.get(f"/genre/{kind}/list", params={"language": "ja-JP"})
        return {g["id"]: g["name"] for g in data.get("genres", [])}

    def discover_jp_prime(
        self,
        kind: str,
        providers: str,
        page: int,
        sort_by: str = "popularity.desc",
    ) -> dict[str, Any]:
        return self.get(
            f"/discover/{kind}",
            params={
                "language": "ja-JP",
                "watch_region": "JP",
                "with_watch_providers": providers,
                "sort_by": sort_by,
                "page": page,
            },
        )


def normalize_tmdb_item(
    item: dict[str, Any],
    kind: str,
    genre_map: dict[int, str],
) -> dict[str, Any]:
    media_type = "movie" if kind == "movie" else "series"
    tmdb_id = int(item["id"])
    title_ja = (item.get("title") if kind == "movie" else item.get("name")) or ""
    title_en = (item.get("original_title") if kind == "movie" else item.get("original_name")) or ""
    date_raw = (item.get("release_date") if kind == "movie" else item.get("first_air_date")) or ""
    release_year = int(date_raw[:4]) if len(date_raw) >= 4 and date_raw[:4].isdigit() else None
    genres = [genre_map[gid] for gid in item.get("genre_ids", []) if gid in genre_map]
    backdrop_path = item.get("backdrop_path") or ""
    backdrop_url = f"{TMDB_IMAGE_BASE}{backdrop_path}" if backdrop_path else ""
    vote_avg = item.get("vote_average")
    vote_average = round(float(vote_avg), 1) if isinstance(vote_avg, (int, float)) and vote_avg > 0 else None

    return {
        "id": f"tmdb-{kind}-{tmdb_id}",
        "tmdb_id": tmdb_id,
        "media_type": media_type,
        "title_ja": title_ja or title_en or f"TMDB #{tmdb_id}",
        "title_en": title_en,
        "release_year": release_year,
        "genres": genres,
        "vote_average": vote_average,
        "overview": (item.get("overview") or "").strip(),
        "backdrop_url": backdrop_url,
        "primary_asin": "",
        "tmdb_fetched_at": utc_now_iso(),
    }


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Fetch JP Amazon Prime Video titles from TMDB.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite DB path")
    parser.add_argument(
        "--media-type",
        choices=["all", "movie", "tv"],
        default="all",
        help="Media type to fetch",
    )
    parser.add_argument(
        "--providers",
        default="9|10",
        help="TMDB JP watch provider IDs separated by '|' (default: '9|10' = Prime + Amazon Video)",
    )
    parser.add_argument("--max-pages", type=int, default=15, help="Max pages per media type (20 titles/page)")
    parser.add_argument("--delay", type=float, default=0.25, help="Delay between requests in seconds")
    args = parser.parse_args()

    token = os.getenv("TMDB_ACCESS_TOKEN", "").strip()
    if not token:
        print(
            "Error: TMDB_ACCESS_TOKEN is not set. Copy .env.example to .env and add your TMDB v4 Read Access Token.",
            file=sys.stderr,
        )
        return 1

    client = TmdbClient(token, delay=args.delay)
    conn = get_connection(args.db)
    kinds = ["movie", "tv"] if args.media_type == "all" else [args.media_type]
    total_saved = 0

    for kind in kinds:
        genre_map = client.fetch_genre_map(kind)
        print(f"[TMDB] Fetching JP Prime Video {kind} catalog (providers={args.providers})...")
        for page in range(1, args.max_pages + 1):
            payload = client.discover_jp_prime(kind, args.providers, page)
            results = payload.get("results", [])
            total_pages = min(int(payload.get("total_pages", 1)), 500)
            if not results:
                break
            for item in results:
                normalized = normalize_tmdb_item(item, kind, genre_map)
                upsert_title(conn, normalized)
                total_saved += 1
            conn.commit()
            print(f"  - {kind}: page {page}/{min(args.max_pages, total_pages)} ({len(results)} titles)")
            if page >= total_pages:
                break

    record_scrape_status(conn, "tmdb_last_run", "ok", f"saved={total_saved}")
    conn.close()
    print(f"[TMDB] Done. Upserted {total_saved} titles into {args.db}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
