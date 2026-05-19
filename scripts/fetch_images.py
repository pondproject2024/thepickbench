#!/usr/bin/env python3
"""
fetch_images.py - Fetch real Amazon product images for every ASIN in data.js
and write the URLs back as `image: "..."` fields on each product.

Adapted from niche-comparison-site/scripts/fix-blob-images.py - same rotating
User-Agent + delay strategy, no proxies (works for small catalogs).

Usage:
    pip install requests beautifulsoup4
    python scripts/fetch_images.py            # update all products
    python scripts/fetch_images.py --dry-run  # preview without writing
    python scripts/fetch_images.py --asin B09XS7JWHH  # single product
"""

import argparse
import json
import os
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
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
]

AMAZON_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

ASIN_RE = re.compile(r'asin:\s*"([A-Z0-9]{10})"')
ID_RE = re.compile(r'id:\s*"([a-z0-9-]+)"')


def read_products_from_datajs() -> list[dict]:
    """Extract id/asin pairs from data.js without parsing it as JS."""
    text = DATA_JS.read_text(encoding="utf-8")
    products = []
    # Walk line-by-line. Track id and asin for each product entry.
    current = {}
    for line in text.splitlines():
        m_id = re.search(r'\bid:\s*"([a-z0-9-]+)"', line)
        if m_id:
            if current.get("id"):
                products.append(current)
            current = {"id": m_id.group(1)}
        m_asin = re.search(r'\basin:\s*"([A-Z0-9+\-]{4,})"', line)
        if m_asin and "id" in current:
            current["asin"] = m_asin.group(1)
        m_image = re.search(r'\bimage:\s*"([^"]+)"', line)
        if m_image and "id" in current:
            current["image"] = m_image.group(1)
    if current.get("id"):
        products.append(current)
    return products


def fetch_image_url(asin: str, session: requests.Session) -> str | None:
    """Scrape Amazon product page and return the og:image URL."""
    url = f"https://www.amazon.com/dp/{asin}"
    headers = {**AMAZON_HEADERS, "User-Agent": random.choice(USER_AGENTS)}
    try:
        r = session.get(url, headers=headers, timeout=15, allow_redirects=True)
        if r.status_code != 200:
            print(f"    HTTP {r.status_code}")
            return None
        soup = BeautifulSoup(r.text, "html.parser")
        # og:image is the canonical product image
        og = soup.find("meta", attrs={"property": "og:image"})
        if og and og.get("content"):
            return og["content"]
        # fallback to landingImage
        img = soup.find("img", id="landingImage")
        if img and img.get("src"):
            return img["src"]
        # fallback to image_src link
        link = soup.find("link", rel="image_src")
        if link and link.get("href"):
            return link["href"]
        return None
    except Exception as e:
        print(f"    error: {e}")
        return None


def write_image_to_datajs(product_id: str, image_url: str) -> bool:
    """Insert or update `image: "..."` for the given product id in data.js."""
    text = DATA_JS.read_text(encoding="utf-8")
    # Pattern: find the product entry by id, then update or add the image field
    # Each entry looks like: { id: "sony-wh1000xm5", name: "...", ..., asin: "...", ..., color: "..." },
    # We add the image field right after the asin field.

    # If the image field already exists on this product, replace it.
    existing = re.search(
        r'(\{[^{}]*\bid:\s*"' + re.escape(product_id) + r'"[^{}]*\bimage:\s*")([^"]*)(")',
        text,
    )
    if existing:
        new_text = text[: existing.start(2)] + image_url + text[existing.end(2):]
    else:
        # Insert after the asin field
        m = re.search(
            r'(\{[^{}]*\bid:\s*"' + re.escape(product_id) + r'"[^{}]*\basin:\s*"[^"]+",)',
            text,
        )
        if not m:
            return False
        insert_at = m.end()
        new_text = text[:insert_at] + f' image: "{image_url}",' + text[insert_at:]

    DATA_JS.write_text(new_text, encoding="utf-8")
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="don't write changes")
    parser.add_argument("--asin", help="only update this single ASIN")
    parser.add_argument("--force", action="store_true", help="re-fetch even if image already set")
    parser.add_argument("--delay", type=float, default=2.5, help="seconds between requests")
    args = parser.parse_args()

    products = read_products_from_datajs()
    if args.asin:
        products = [p for p in products if p.get("asin") == args.asin]

    needs_image = [p for p in products if p.get("asin") and (args.force or not p.get("image"))]
    print(f"Found {len(products)} products with ASINs, {len(needs_image)} need images")
    if not needs_image:
        print("Nothing to do.")
        return

    session = requests.Session()
    updated = skipped = failed = 0
    for i, p in enumerate(needs_image, 1):
        asin = p["asin"]
        pid = p["id"]
        print(f"[{i}/{len(needs_image)}] {pid} (ASIN {asin}) ... ", end="", flush=True)
        url = fetch_image_url(asin, session)
        if not url:
            print("FAILED")
            failed += 1
        elif args.dry_run:
            print(f"would set: {url}")
            updated += 1
        else:
            if write_image_to_datajs(pid, url):
                print(f"OK -> {url[:80]}")
                updated += 1
            else:
                print("FAILED to write")
                failed += 1
        # be polite
        if i < len(needs_image):
            time.sleep(args.delay + random.uniform(0, 1.5))

    print()
    print(f"Summary: updated={updated}, failed={failed}")
    if args.dry_run:
        print("(dry run - no changes written)")


if __name__ == "__main__":
    main()
