#!/usr/bin/env python3
"""
find_amazon_products.py - For each product in data.js, search Amazon by brand
+ name, take the first result, and write back its real ASIN + image URL.

This fixes the catalog: the original ASINs were placeholder guesses; this
queries Amazon to resolve them to real listings.

Usage:
    pip install requests beautifulsoup4
    python scripts/find_amazon_products.py             # update all products
    python scripts/find_amazon_products.py --dry-run   # preview
    python scripts/find_amazon_products.py --id sony-wh1000xm5
"""

import argparse
import json
import random
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote_plus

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
    """Pull id, brand, name, asin, image triples from data.js."""
    text = DATA_JS.read_text(encoding="utf-8")
    products, cur = [], {}
    for line in text.splitlines():
        m = re.search(r'\bid:\s*"([a-z0-9-]+)"', line)
        if m:
            if cur.get("id"):
                products.append(cur)
            cur = {"id": m.group(1)}
        m = re.search(r'\bbrand:\s*"([^"]+)"', line)
        if m and "id" in cur and "brand" not in cur:
            cur["brand"] = m.group(1)
        m = re.search(r'\bname:\s*"([^"]+)"', line)
        if m and "id" in cur and "name" not in cur:
            cur["name"] = m.group(1)
        m = re.search(r'\basin:\s*"([^"]+)"', line)
        if m and "id" in cur:
            cur["asin"] = m.group(1)
        m = re.search(r'\bimage:\s*"([^"]+)"', line)
        if m and "id" in cur:
            cur["image"] = m.group(1)
    if cur.get("id"):
        products.append(cur)
    return products


def upgrade_image_size(url: str) -> str:
    """Replace small Amazon image suffixes with the larger _SL1500_ variant."""
    if not url:
        return url
    return re.sub(r'\._(?:AC_)?S[XY]?\d+(?:_S[XY]\d+)?(?:_QL\d+)?(?:_FMwebp)?_', '._AC_SL1500_', url)


def search_amazon(query: str, session: requests.Session) -> tuple[str | None, str | None]:
    """Return (asin, image_url) for the first plausible result."""
    url = f"https://www.amazon.com/s?k={quote_plus(query)}"
    headers = {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
    }
    try:
        r = session.get(url, headers=headers, timeout=20, allow_redirects=True)
        if r.status_code != 200:
            print(f"    HTTP {r.status_code}")
            return None, None
        soup = BeautifulSoup(r.text, "html.parser")
        # Search results: div[data-asin][data-component-type=s-search-result]
        for div in soup.select("div[data-asin][data-component-type='s-search-result']"):
            asin = div.get("data-asin")
            if not asin or not re.match(r"^[A-Z0-9]{10}$", asin):
                continue
            # Skip sponsored slots (often less canonical)
            if div.select_one(".s-sponsored-label-info-icon"):
                continue
            img = div.select_one("img.s-image")
            if img and img.get("src"):
                return asin, upgrade_image_size(img["src"])
            return asin, None
        # Fallback: any div with valid data-asin
        for div in soup.select("div[data-asin]"):
            asin = div.get("data-asin")
            if asin and re.match(r"^[A-Z0-9]{10}$", asin):
                img = div.select_one("img.s-image")
                src = img.get("src") if img else None
                return asin, upgrade_image_size(src) if src else None
        return None, None
    except Exception as e:
        print(f"    error: {e}")
        return None, None


def write_field(product_id: str, field: str, value: str) -> bool:
    text = DATA_JS.read_text(encoding="utf-8")
    # Update if exists, otherwise insert after asin
    rx_existing = re.compile(
        r'(\{[^{}]*\bid:\s*"' + re.escape(product_id) + r'"[^{}]*\b' + field + r':\s*")([^"]*)(")',
        re.DOTALL,
    )
    m = rx_existing.search(text)
    if m:
        new = text[: m.end(1)] + value + text[m.end(2):]
        DATA_JS.write_text(new, encoding="utf-8")
        return True
    # Insert after asin field
    rx_after_asin = re.compile(
        r'(\{[^{}]*\bid:\s*"' + re.escape(product_id) + r'"[^{}]*\basin:\s*"[^"]*",)',
        re.DOTALL,
    )
    m = rx_after_asin.search(text)
    if m:
        new = text[: m.end()] + f' {field}: "{value}",' + text[m.end():]
        DATA_JS.write_text(new, encoding="utf-8")
        return True
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--id", help="only update this product id")
    parser.add_argument("--delay", type=float, default=2.0)
    parser.add_argument("--force", action="store_true", help="re-resolve even if image already set")
    args = parser.parse_args()

    products = read_products()
    if args.id:
        products = [p for p in products if p["id"] == args.id]

    todo = [p for p in products if p.get("brand") and p.get("name") and (args.force or not p.get("image"))]
    print(f"{len(products)} products total, {len(todo)} need images")

    session = requests.Session()
    ok = fail = 0
    for i, p in enumerate(todo, 1):
        query = f"{p['brand']} {p['name']}"
        print(f"[{i}/{len(todo)}] {p['id']} :: {query} ... ", end="", flush=True)
        asin, image = search_amazon(query, session)
        if not asin and not image:
            print("FAILED (no result)")
            fail += 1
        else:
            if args.dry_run:
                print(f"would set asin={asin} image={(image or '-')[:80]}")
                ok += 1
            else:
                if asin and asin != p.get("asin"):
                    write_field(p["id"], "asin", asin)
                if image:
                    write_field(p["id"], "image", image)
                print(f"asin={asin} image={(image or '-')[:80]}")
                ok += 1
        if i < len(todo):
            time.sleep(args.delay + random.uniform(0, 1.0))

    print()
    print(f"Summary: resolved={ok}, failed={fail}")


if __name__ == "__main__":
    main()
