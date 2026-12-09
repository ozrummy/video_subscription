#!/usr/bin/env python3
"""One-command batch runner to expand and refresh the Prime Video Japan catalog.

Steps:
  1. (Optional) Discover new Prime Video JP ASINs across categories (`discover_amazon_jp.py`)
  2. Fetch/update AV badges & sibling seasons (`fetch_amazon_specs.py --from-db --discover-seasons`)
  3. Build compact production JSON (`build_catalog.py --minify`)

Usage:
    # Daily / weekly incremental update (safe batch size)
    python3 scripts/run_catalog_update.py --discover-pages 2 --fetch-limit 40

    # Spec refresh only (skip category discovery)
    python3 scripts/run_catalog_update.py --skip-discover --fetch-limit 50 --playwright
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def run_step(cmd: list[str], allow_bot_pause: bool = False) -> int:
    print(f"\n>>> {' '.join(cmd)}")
    proc = subprocess.run(cmd)
    if proc.returncode == 2 and allow_bot_pause:
        print("[Info] Amazon bot-check pause detected; keeping saved progress and building catalog.")
        return 0
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Run full Prime Video JP catalog update pipeline.")
    parser.add_argument("--skip-discover", action="store_true", help="Skip category ASIN discovery")
    parser.add_argument("--discover-pages", type=int, default=2, help="Pages per category during discovery")
    parser.add_argument("--fetch-limit", type=int, default=40, help="Max ASIN detail pages to fetch")
    parser.add_argument("--stale-days", type=int, default=7, help="Refresh specs older than N days")
    parser.add_argument("--playwright", action="store_true", help="Use Playwright Chromium")
    parser.add_argument(
        "--base-url",
        default="https://video-subscription.pages.dev",
        help="Site base URL for sitemap.xml",
    )
    args = parser.parse_args()

    py = sys.executable

    if not args.skip_discover:
        discover_cmd = [
            py,
            str(SCRIPTS_DIR / "discover_amazon_jp.py"),
            "--pages-per-category",
            str(args.discover_pages),
        ]
        if args.playwright:
            discover_cmd.append("--playwright")
        rc = run_step(discover_cmd, allow_bot_pause=True)
        if rc != 0:
            return rc

    fetch_cmd = [
        py,
        str(SCRIPTS_DIR / "fetch_amazon_specs.py"),
        "--from-db",
        "--discover-seasons",
        "--limit",
        str(args.fetch_limit),
        "--stale-days",
        str(args.stale_days),
    ]
    if args.playwright:
        fetch_cmd.append("--playwright")
    rc = run_step(fetch_cmd, allow_bot_pause=True)
    if rc != 0:
        return rc

    build_cmd = [
        py,
        str(SCRIPTS_DIR / "build_catalog.py"),
        "--minify",
        "--base-url",
        args.base_url,
    ]
    return run_step(build_cmd)


if __name__ == "__main__":
    raise SystemExit(main())
