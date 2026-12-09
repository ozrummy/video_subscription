"""SQLite storage layer for Prime Video Japan AV-spec catalog."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "catalog.sqlite"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    init_schema(conn)
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS titles (
            id TEXT PRIMARY KEY,
            tmdb_id INTEGER,
            media_type TEXT NOT NULL CHECK (media_type IN ('movie', 'series')),
            title_ja TEXT NOT NULL,
            title_en TEXT DEFAULT '',
            release_year INTEGER,
            genres_json TEXT NOT NULL DEFAULT '[]',
            vote_average REAL,
            overview TEXT DEFAULT '',
            backdrop_url TEXT DEFAULT '',
            primary_asin TEXT DEFAULT '',
            tmdb_fetched_at TEXT DEFAULT '',
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_titles_tmdb ON titles(media_type, tmdb_id);

        CREATE TABLE IF NOT EXISTS amazon_editions (
            asin TEXT PRIMARY KEY,
            title_id TEXT NOT NULL,
            label TEXT NOT NULL DEFAULT '本編',
            viewing_tier TEXT NOT NULL DEFAULT 'unknown'
                CHECK (viewing_tier IN ('prime', 'paid', 'partial', 'unknown')),
            access_methods_json TEXT NOT NULL DEFAULT '[]',
            channel TEXT DEFAULT '',
            video_formats_json TEXT NOT NULL DEFAULT '[]',
            audio_formats_json TEXT NOT NULL DEFAULT '[]',
            accessibility_json TEXT NOT NULL DEFAULT '[]',
            amazon_url TEXT NOT NULL,
            last_checked TEXT NOT NULL,
            FOREIGN KEY (title_id) REFERENCES titles(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_editions_title_id ON amazon_editions(title_id);

        CREATE TABLE IF NOT EXISTS scrape_log (
            key TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            detail TEXT DEFAULT '',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS fetched_asins (
            asin TEXT PRIMARY KEY,
            canonical_asin TEXT NOT NULL,
            fetched_at TEXT NOT NULL
        );
        """
    )
    conn.commit()


def upsert_title(conn: sqlite3.Connection, title: dict[str, Any]) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO titles (
            id, tmdb_id, media_type, title_ja, title_en, release_year,
            genres_json, vote_average, overview, backdrop_url,
            primary_asin, tmdb_fetched_at, updated_at
        ) VALUES (
            :id, :tmdb_id, :media_type, :title_ja, :title_en, :release_year,
            :genres_json, :vote_average, :overview, :backdrop_url,
            :primary_asin, :tmdb_fetched_at, :updated_at
        )
        ON CONFLICT(id) DO UPDATE SET
            tmdb_id = COALESCE(excluded.tmdb_id, titles.tmdb_id),
            title_ja = excluded.title_ja,
            title_en = CASE WHEN excluded.title_en != '' THEN excluded.title_en ELSE titles.title_en END,
            release_year = COALESCE(excluded.release_year, titles.release_year),
            genres_json = CASE WHEN excluded.genres_json != '[]' THEN excluded.genres_json ELSE titles.genres_json END,
            vote_average = COALESCE(excluded.vote_average, titles.vote_average),
            overview = CASE WHEN excluded.overview != '' THEN excluded.overview ELSE titles.overview END,
            backdrop_url = CASE WHEN excluded.backdrop_url != '' THEN excluded.backdrop_url ELSE titles.backdrop_url END,
            primary_asin = CASE WHEN excluded.primary_asin != '' THEN excluded.primary_asin ELSE titles.primary_asin END,
            tmdb_fetched_at = CASE WHEN excluded.tmdb_fetched_at != '' THEN excluded.tmdb_fetched_at ELSE titles.tmdb_fetched_at END,
            updated_at = excluded.updated_at
        """,
        {
            "id": title["id"],
            "tmdb_id": title.get("tmdb_id"),
            "media_type": title["media_type"],
            "title_ja": title["title_ja"],
            "title_en": title.get("title_en", ""),
            "release_year": title.get("release_year"),
            "genres_json": json.dumps(title.get("genres", []), ensure_ascii=False),
            "vote_average": title.get("vote_average"),
            "overview": title.get("overview", ""),
            "backdrop_url": title.get("backdrop_url", ""),
            "primary_asin": title.get("primary_asin", ""),
            "tmdb_fetched_at": title.get("tmdb_fetched_at", ""),
            "updated_at": now,
        },
    )


def upsert_edition(conn: sqlite3.Connection, edition: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO amazon_editions (
            asin, title_id, label, viewing_tier, access_methods_json,
            channel, video_formats_json, audio_formats_json, accessibility_json,
            amazon_url, last_checked
        ) VALUES (
            :asin, :title_id, :label, :viewing_tier, :access_methods_json,
            :channel, :video_formats_json, :audio_formats_json, :accessibility_json,
            :amazon_url, :last_checked
        )
        ON CONFLICT(asin) DO UPDATE SET
            title_id = excluded.title_id,
            label = excluded.label,
            viewing_tier = excluded.viewing_tier,
            access_methods_json = excluded.access_methods_json,
            channel = excluded.channel,
            video_formats_json = excluded.video_formats_json,
            audio_formats_json = excluded.audio_formats_json,
            accessibility_json = excluded.accessibility_json,
            amazon_url = excluded.amazon_url,
            last_checked = excluded.last_checked
        """,
        {
            "asin": edition["asin"],
            "title_id": edition["title_id"],
            "label": edition.get("label", "本編"),
            "viewing_tier": edition.get("viewing_tier", "unknown"),
            "access_methods_json": json.dumps(edition.get("access_methods", []), ensure_ascii=False),
            "channel": edition.get("channel", ""),
            "video_formats_json": json.dumps(edition.get("video_formats", []), ensure_ascii=False),
            "audio_formats_json": json.dumps(edition.get("audio_formats", []), ensure_ascii=False),
            "accessibility_json": json.dumps(edition.get("accessibility", []), ensure_ascii=False),
            "amazon_url": edition.get(
                "amazon_url", f"https://www.amazon.co.jp/gp/video/detail/{edition['asin']}/"
            ),
            "last_checked": edition.get("last_checked", utc_now_iso()[:10]),
        },
    )


def record_scrape_status(conn: sqlite3.Connection, key: str, status: str, detail: str = "") -> None:
    conn.execute(
        """
        INSERT INTO scrape_log (key, status, detail, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET
            status = excluded.status,
            detail = excluded.detail,
            updated_at = excluded.updated_at
        """,
        (key, status, detail, utc_now_iso()),
    )
    conn.commit()
