#!/usr/bin/env python3
"""
fetch_galleries.py - For each product with an ASIN, scrape Amazon for the
additional product photos (the thumbnails next to the main image) and add
them to data.js as a `gallery: [...]` array.

Usage:
    pip install requests beautifulsoup4
    python scripts/fetch_galleries.py
    python scripts/fetch_galleries.py --id sony-wh1000xm5
    python scripts/fetch_galleries.py --dry-run
"""

import argparse
import json
import random
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DATA_JS = ROOT / "data.js"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
]


def read_products() -> list[dict]:
    text = DATA_JS.read_text(encoding="utf-8")
    products, cur = [], {}
    for line in text.splitlines():
        m = re.search(r'\bid:\s*"([a-z0-9-]+)"', line)
        if m:
            if cur.get("id"):
                products.append(cur)
            cur = {"id": m.group(1)}
        m = re.search(r'\basin:\s*"([^"]+)"', line)
        if m and "id" in cur:
            cur["asin"] = m.group(1)
        if "gallery: [" in line and "id" in cur:
            cur["has_gallery"] = True
    if cur.get("id"):
        products.append(cur)
    return products


def fetch_gallery(asin: str, session: requests.Session) -> list[str]:
    """Return up to 6 product gallery image URLs from the Amazon product page."""
    url = f"https://www.amazon.com/dp/{asin}"
    headers = {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        r = session.get(url, headers=headers, timeout=20, allow_redirects=True)
        if r.status_code != 200:
            return []
        html = r.text

        urls = []
        # Pattern 1: Amazon embeds a JS block with all gallery URLs under "colorImages":
        # "hiRes":"https://m.media-amazon.com/images/I/HASH.jpg" repeated per image
        for m in re.finditer(r'"hiRes":"(https://[^"]+\.jpg)"', html):
            u = m.group(1).replace("\\u002F", "/").replace("\\/", "/")
            if u not in urls:
                urls.append(u)
        # Pattern 2: imageGalleryData JSON: "large":"..."
        if not urls:
            for m in re.finditer(r'"large":"(https://[^"]+\.jpg)"', html):
                u = m.group(1).replace("\\u002F", "/").replace("\\/", "/")
                if u not in urls:
                    urls.append(u)
        return urls[:6]
    except Exception as e:
        print(f"    error: {e}")
        return []


def write_gallery(product_id: str, urls: list[str]) -> bool:
    text = DATA_JS.read_text(encoding="utf-8")
    new_field = f' gallery: {json.dumps(urls)},'
    # Replace existing gallery field if present
    pattern = re.compile(
        r'(\{[^{}]*\bid:\s*"' + re.escape(product_id) + r'"[^{}]*)\s*gallery:\s*\[[^\]]*\],?',
        re.DOTALL,
    )
    m = pattern.search(text)
    if m:
        new_text = text[: m.end(1)] + new_field + text[m.end():]
        DATA_JS.write_text(new_text, encoding="utf-8")
        return True
    # Otherwise insert after image field
    pattern2 = re.compile(
        r'(\{[^{}]*\bid:\s*"' + re.escape(product_id) + r'"[^{}]*\bimage:\s*"[^"]+",)',
        re.DOTALL,
    )
    m = pattern2.search(text)
    if not m:
        return False
    new_text = text[: m.end()] + new_field + text[m.end():]
    DATA_JS.write_text(new_text, encoding="utf-8")
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--id")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--delay", type=float, default=2.5)
    args = parser.parse_args()

    products = read_products()
    if args.id:
        products = [p for p in products if p["id"] == args.id]

    todo = [p for p in products if p.get("asin") and (args.force or not p.get("has_gallery"))]
    print(f"{len(products)} total, {len(todo)} need galleries")

    session = requests.Session()
    ok = fail = 0
    for i, p in enumerate(todo, 1):
        print(f"[{i}/{len(todo)}] {p['id']} (ASIN {p['asin']}) ... ", end="", flush=True)
        urls = fetch_gallery(p["asin"], session)
        if not urls:
            print("no gallery found")
            fail += 1
        else:
            if args.dry_run:
                print(f"would add {len(urls)} images")
            else:
                if write_gallery(p["id"], urls):
                    print(f"OK ({len(urls)} images)")
                else:
                    print("write failed")
                    fail += 1
                    continue
            ok += 1
        if i < len(todo):
            time.sleep(args.delay + random.uniform(0, 1.0))

    print(f"\nSummary: resolved={ok}, failed={fail}")


if __name__ == "__main__":
    main()
