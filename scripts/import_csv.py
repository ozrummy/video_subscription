#!/usr/bin/env python3
"""Import or update titles and per-season/edition specs from a CSV file.

Useful for:
  1. Seeding initial data or manually curating Dolby Atmos / Dolby Vision titles.
  2. Running a commercial / ad-supported site completely WITHOUT TMDB API data.

Usage:
    python scripts/import_csv.py scripts/sample_seed.csv
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from db import DEFAULT_DB_PATH, get_connection, upsert_edition, upsert_title, utc_now_iso


def split_pipe(value: str) -> list[str]:
    return [part.strip() for part in (value or "").split("|") if part.strip()]


def import_csv(csv_path: Path, db_path: Path = DEFAULT_DB_PATH) -> tuple[int, int]:
    conn = get_connection(db_path)
    titles_count = 0
    editions_count = 0
    today = utc_now_iso()[:10]

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        seen_titles: set[str] = set()
        for row in reader:
            title_id = row["title_id"].strip()
            if not title_id:
                continue

            if title_id not in seen_titles:
                year_raw = (row.get("release_year") or "").strip()
                score_raw = (row.get("vote_average") or "").strip()
                tmdb_raw = (row.get("tmdb_id") or "").strip()
                upsert_title(
                    conn,
                    {
                        "id": title_id,
                        "tmdb_id": int(tmdb_raw) if tmdb_raw.isdigit() else None,
                        "media_type": (row.get("media_type") or "movie").strip(),
                        "title_ja": row["title_ja"].strip(),
                        "title_en": (row.get("title_en") or "").strip(),
                        "release_year": int(year_raw) if year_raw.isdigit() else None,
                        "genres": split_pipe(row.get("genres", "")),
                        "vote_average": float(score_raw) if score_raw else None,
                        "overview": (row.get("overview") or "").strip(),
                        "backdrop_url": (row.get("backdrop_url") or "").strip(),
                        "primary_asin": (row.get("asin") or "").strip(),
                    },
                )
                seen_titles.add(title_id)
                titles_count += 1

            asin = (row.get("asin") or "").strip()
            if asin:
                upsert_edition(
                    conn,
                    {
                        "asin": asin,
                        "title_id": title_id,
                        "label": (row.get("edition_label") or "本編").strip(),
                        "viewing_tier": (row.get("viewing_tier") or "unknown").strip(),
                        "access_methods": split_pipe(row.get("access_methods", "")),
                        "channel": (row.get("channel") or "").strip(),
                        "video_formats": split_pipe(row.get("video_formats", "")),
                        "audio_formats": split_pipe(row.get("audio_formats", "")),
                        "accessibility": split_pipe(row.get("accessibility", "")),
                        "amazon_url": (
                            (row.get("amazon_url") or "").strip()
                            or f"https://www.amazon.co.jp/gp/video/detail/{asin}/"
                        ),
                        "last_checked": (row.get("last_checked") or today).strip(),
                    },
                )
                editions_count += 1

    conn.commit()
    conn.close()
    return titles_count, editions_count


def main() -> int:
    parser = argparse.ArgumentParser(description="Import Prime Video catalog CSV into SQLite.")
    parser.add_argument("csv_file", type=Path, help="Path to CSV file")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite DB path")
    args = parser.parse_args()

    t_cnt, e_cnt = import_csv(args.csv_file, args.db)
    print(f"[CSV] Imported {t_cnt} titles and {e_cnt} editions from {args.csv_file} into {args.db}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
