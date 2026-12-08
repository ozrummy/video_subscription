#!/usr/bin/env python3
"""Unit tests for the Prime Video Japan catalog data pipeline."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from build_catalog import build_catalog
from fetch_amazon_specs import (
    BotCheckDetected,
    extract_asin,
    extract_asins_from_listing_html,
    parse_amazon_detail_html,
)
from import_csv import import_csv


SAMPLE_HTML = """<!DOCTYPE html>
<html lang="ja">
<head><title>リーチャー シーズン2 | Prime Video</title></head>
<body>
  <main>
    <h1 data-automation-id="title">リーチャー 〜正義のアウトロー〜</h1>
    <span data-automation-id="release-year-badge">2023</span>
    <div data-automation-id="synopsis">元憲兵隊捜査官リーチャーが巨大な陰謀を追う。</div>
    <div data-testid="genre-texts"><a href="#">アクション</a><a href="#">犯罪</a></div>
    <div data-automation-id="atf-entitlement-message">プライム会員特典で視聴できます</div>
    <div class="dv-node-dp-badges">
      <span aria-label="UHD">UHD</span>
      <span aria-label="Dolby Vision">Dolby Vision</span>
      <span aria-label="Dolby Atmos">Dolby Atmos</span>
      <span aria-label="5.1">5.1</span>
      <span aria-label="字幕">CC</span>
      <span aria-label="音声ガイド">AD</span>
    </div>
    <a href="/gp/video/detail/B09ML12437/">シーズン1</a>
    <a href="/gp/video/detail/B0CL428K5H/">シーズン2</a>
  </main>
  <script type="text/template">
    {
      "props": {
        "state": {
          "detail": {
            "headerDetail": {
              "B0CL428K5H": {
                "titleId": "B0CL428K5H",
                "seasonNumber": 2,
                "isPrime": true,
                "isHdr": true,
                "badges": ["UHD", "Dolby Vision", "Dolby Atmos"]
              }
            }
          }
        }
      }
    }
  </script>
</body>
</html>
"""

CAPTCHA_HTML = """<!DOCTYPE html>
<html><body>
  <form action="/errors/validateCaptcha">ロボットによるアクセスではないことを確認しています</form>
</body></html>
"""


class PipelineTests(unittest.TestCase):
    def test_extract_asin(self) -> None:
        self.assertEqual(extract_asin("B0CL428K5H"), "B0CL428K5H")
        self.assertEqual(
            extract_asin("https://www.amazon.co.jp/gp/video/detail/B09ML12437/ref=atv_dp"),
            "B09ML12437",
        )
        self.assertEqual(extract_asin("https://www.amazon.co.jp/dp/b07ftr5b3x"), "B07FTR5B3X")
        self.assertIsNone(extract_asin("https://example.com/no-asin"))
        self.assertEqual(
            extract_asins_from_listing_html(SAMPLE_HTML),
            ["B09ML12437", "B0CL428K5H"],
        )

    def test_parse_amazon_detail_html(self) -> None:
        spec = parse_amazon_detail_html(SAMPLE_HTML, "B0CL428K5H")
        self.assertEqual(spec.title, "リーチャー 〜正義のアウトロー〜")
        self.assertEqual(spec.media_type, "series")
        self.assertEqual(spec.release_year, 2023)
        self.assertEqual(spec.genres, ["アクション", "犯罪"])
        self.assertIn("巨大な陰謀", spec.overview)
        self.assertEqual(spec.label, "シーズン2")
        self.assertEqual(spec.viewing_tier, "prime")
        self.assertIn("prime", spec.access_methods)
        self.assertEqual(spec.video_formats, ["UHD", "HDR", "Dolby Vision"])
        self.assertEqual(spec.audio_formats, ["Dolby Atmos", "5.1ch"])
        self.assertEqual(spec.accessibility, ["字幕", "音声ガイド"])
        self.assertIn(("B09ML12437", "シーズン1"), spec.sibling_seasons)

    def test_bot_check_detection(self) -> None:
        with self.assertRaises(BotCheckDetected):
            parse_amazon_detail_html(CAPTCHA_HTML, "B0CL428K5H")

    def test_csv_import_and_build_catalog(self) -> None:
        seed_csv = Path(__file__).resolve().parent / "sample_seed.csv"
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.sqlite"
            out_path = Path(tmpdir) / "catalog.json"

            titles_cnt, editions_cnt = import_csv(seed_csv, db_path)
            self.assertEqual(titles_cnt, 25)
            self.assertGreater(editions_cnt, titles_cnt)

            payload = build_catalog(db_path, out_path)
            self.assertTrue(out_path.exists())
            parsed = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(parsed["stats"]["total"], 25)
            self.assertGreaterEqual(parsed["stats"]["dolby_atmos"], 14)

            by_id = {t["id"]: t for t in parsed["titles"]}
            # Multi-season rollup: Reacher has S1 (5.1ch) + S2/S3 (Dolby Atmos + Dolby Vision)
            reacher = by_id["prime-reacher"]
            self.assertEqual(len(reacher["editions"]), 3)
            self.assertIn("Dolby Atmos", reacher["audio_formats"])
            self.assertIn("Dolby Vision", reacher["video_formats"])
            self.assertEqual(reacher["viewing_tier"], "prime")

            # Partial free rollup: Yellowstone has S1 (prime) + S4 (paid channel)
            yellowstone = by_id["prime-yellowstone"]
            self.assertEqual(yellowstone["viewing_tier"], "partial")
            self.assertIn("Paramount+", yellowstone["channels"])


if __name__ == "__main__":
    unittest.main()
