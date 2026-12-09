#!/usr/bin/env python3
"""Compile SQLite catalog into static JSON (`site/data/catalog.json`) and optional sitemap.

Usage:
    python scripts/build_catalog.py
    python scripts/build_catalog.py --base-url https://example.com
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from db import DEFAULT_DB_PATH, get_connection, utc_now_iso

DEFAULT_OUTPUT = Path(__file__).resolve().parent.parent / "site" / "data" / "catalog.json"

VIDEO_ORDER = ["UHD", "HDR", "Dolby Vision"]
AUDIO_ORDER = ["Dolby Atmos", "5.1ch"]
ACCESSIBILITY_ORDER = ["字幕", "音声ガイド"]
METHOD_ORDER = ["prime", "rent", "buy", "channel"]


def _ordered_union(lists: list[list[str]], order: list[str]) -> list[str]:
    present = {item for sub in lists for item in sub}
    ordered = [item for item in order if item in present]
    extras = sorted(present - set(order))
    return ordered + extras


def _rollup_viewing_tier(editions: list[dict[str, Any]]) -> str:
    if not editions:
        return "unknown"
    tiers = {e["viewing_tier"] for e in editions}
    if "partial" in tiers:
        return "partial"
    if "prime" in tiers and "paid" in tiers:
        return "partial"
    if "prime" in tiers:
        return "prime"
    if "paid" in tiers:
        return "paid"
    return "unknown"


def build_catalog(
    db_path: Path = DEFAULT_DB_PATH,
    output_path: Path = DEFAULT_OUTPUT,
    minify: bool = False,
) -> dict[str, Any]:
    conn = get_connection(db_path)
    title_rows = conn.execute("SELECT * FROM titles ORDER BY title_ja COLLATE NOCASE ASC").fetchall()
    edition_rows = conn.execute("SELECT * FROM amazon_editions ORDER BY label ASC, asin ASC").fetchall()
    conn.close()

    editions_by_title: dict[str, list[dict[str, Any]]] = {}
    for er in edition_rows:
        ed = {
            "asin": er["asin"],
            "label": er["label"],
            "viewing_tier": er["viewing_tier"],
            "access_methods": json.loads(er["access_methods_json"]),
            "channel": er["channel"] or "",
            "video_formats": json.loads(er["video_formats_json"]),
            "audio_formats": json.loads(er["audio_formats_json"]),
            "accessibility": json.loads(er["accessibility_json"]),
            "amazon_url": er["amazon_url"],
            "last_checked": er["last_checked"],
        }
        editions_by_title.setdefault(er["title_id"], []).append(ed)

    compiled_titles: list[dict[str, Any]] = []
    for tr in title_rows:
        editions = editions_by_title.get(tr["id"], [])
        viewing_tier = _rollup_viewing_tier(editions)
        access_methods = _ordered_union([e["access_methods"] for e in editions], METHOD_ORDER)
        video_formats = _ordered_union([e["video_formats"] for e in editions], VIDEO_ORDER)
        audio_formats = _ordered_union([e["audio_formats"] for e in editions], AUDIO_ORDER)
        accessibility = _ordered_union([e["accessibility"] for e in editions], ACCESSIBILITY_ORDER)
        channels = sorted({e["channel"] for e in editions if e["channel"]})
        primary_asin = tr["primary_asin"] or (editions[0]["asin"] if editions else "")
        amazon_url = (
            editions[0]["amazon_url"]
            if editions
            else (f"https://www.amazon.co.jp/gp/video/detail/{primary_asin}/" if primary_asin else "")
        )
        last_checked = max((e["last_checked"] for e in editions), default=tr["updated_at"][:10])

        # Skip unfetched discovery stubs that don't have a real title or any verified edition yet
        if tr["title_ja"].startswith("取得待ち (") and not editions:
            continue

        compiled_titles.append(
            {
                "id": tr["id"],
                "platform": "prime_video",
                "tmdb_id": tr["tmdb_id"],
                "media_type": tr["media_type"],
                "title_ja": tr["title_ja"],
                "title_en": tr["title_en"] or "",
                "release_year": tr["release_year"],
                "genres": json.loads(tr["genres_json"]),
                "vote_average": tr["vote_average"],
                "overview": tr["overview"] or "",
                "backdrop_url": tr["backdrop_url"] or "",
                "viewing_tier": viewing_tier,
                "access_methods": access_methods,
                "channels": channels,
                "video_formats": video_formats,
                "audio_formats": audio_formats,
                "accessibility": accessibility,
                "primary_asin": primary_asin,
                "amazon_url": amazon_url,
                "last_checked": last_checked,
                "editions": editions,
            }
        )

    stats = {
        "total": len(compiled_titles),
        "prime_included": sum(1 for t in compiled_titles if t["viewing_tier"] == "prime"),
        "paid_only": sum(1 for t in compiled_titles if t["viewing_tier"] == "paid"),
        "partial_free": sum(1 for t in compiled_titles if t["viewing_tier"] == "partial"),
        "unknown": sum(1 for t in compiled_titles if t["viewing_tier"] == "unknown"),
        "uhd": sum(1 for t in compiled_titles if "UHD" in t["video_formats"]),
        "hdr": sum(1 for t in compiled_titles if "HDR" in t["video_formats"]),
        "dolby_vision": sum(1 for t in compiled_titles if "Dolby Vision" in t["video_formats"]),
        "dolby_atmos": sum(1 for t in compiled_titles if "Dolby Atmos" in t["audio_formats"]),
        "surround_51": sum(1 for t in compiled_titles if "5.1ch" in t["audio_formats"]),
    }

    payload = {
        "generated_at": utc_now_iso(),
        "region": "JP",
        "stats": stats,
        "titles": compiled_titles,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if minify:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    else:
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    output_path.write_text(text, encoding="utf-8")
    return payload


def write_sitemap(site_dir: Path, base_url: str, lastmod: str) -> None:
    clean_base = base_url.rstrip("/")
    pages = ["/", "/guide.html", "/devices.html", "/about.html", "/privacy.html"]
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path in pages:
        lines.append("  <url>")
        lines.append(f"    <loc>{clean_base}{path}</loc>")
        lines.append(f"    <lastmod>{lastmod}</lastmod>")
        lines.append("  </url>")
    lines.append("</urlset>")
    (site_dir / "sitemap.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build site/data/catalog.json from SQLite.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite DB path")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output JSON path")
    parser.add_argument("--base-url", default="", help="Optional site base URL to also generate sitemap.xml")
    parser.add_argument("--minify", action="store_true", help="Write compact minified JSON (recommended for 1000+ titles)")
    args = parser.parse_args()

    payload = build_catalog(args.db, args.output, minify=args.minify)
    s = payload["stats"]
    print(
        f"[Build] Wrote {s['total']} titles to {args.output} "
        f"(Prime={s['prime_included']}, UHD={s['uhd']}, DV={s['dolby_vision']}, Atmos={s['dolby_atmos']}, 5.1ch={s['surround_51']})."
    )
    if args.base_url:
        site_dir = args.output.parent.parent
        write_sitemap(site_dir, args.base_url, payload["generated_at"][:10])
        print(f"[Build] Wrote {site_dir / 'sitemap.xml'}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
