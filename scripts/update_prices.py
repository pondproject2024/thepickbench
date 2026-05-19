#!/usr/bin/env python3
"""
update_prices.py - Refresh `p.price` in data.js by scraping current Amazon
prices, and append daily snapshots to data/price_history.json.

Adapted from niche-comparison-site/scripts/price_update_proxy.py with the
proxy rotation removed (works fine for ~52 products from a residential IP).
If you ever hit rate limits, port the proxy logic from the original script.

Usage:
    pip install requests beautifulsoup4
    python scripts/update_prices.py             # update all
    python scripts/update_prices.py --dry-run   # preview
    python scripts/update_prices.py --asin B09XS7JWHH
"""

import argparse
import json
import os
import random
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DATA_JS = ROOT / "data.js"
HISTORY = ROOT / "data" / "price_history.json"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
]


def read_products() -> list[dict]:
    """Walk data.js and collect id/asin/price triples per product."""
    text = DATA_JS.read_text(encoding="utf-8")
    products, current = [], {}
    for line in text.splitlines():
        m_id = re.search(r'\bid:\s*"([a-z0-9-]+)"', line)
        if m_id:
            if current.get("id"):
                products.append(current)
            current = {"id": m_id.group(1)}
        m_asin = re.search(r'\basin:\s*"([A-Z0-9+\-]{4,})"', line)
        if m_asin and "id" in current:
            current["asin"] = m_asin.group(1)
        m_price = re.search(r'\bprice:\s*(\d+(?:\.\d+)?)', line)
        if m_price and "id" in current and "price" not in current:
            current["price"] = float(m_price.group(1))
    if current.get("id"):
        products.append(current)
    return products


def fetch_price(asin: str, session: requests.Session) -> float | None:
    """Return current USD price for an ASIN, or None on failure."""
    url = f"https://www.amazon.com/dp/{asin}"
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "User-Agent": random.choice(USER_AGENTS),
    }
    try:
        r = session.get(url, headers=headers, timeout=15, allow_redirects=True)
        if r.status_code != 200:
            return None
        soup = BeautifulSoup(r.text, "html.parser")
        # Modern price: span.a-price > span.a-offscreen (e.g. "$348.00")
        sel = soup.select_one("span.a-price span.a-offscreen")
        if sel:
            txt = sel.get_text(strip=True)
            m = re.search(r"\$([\d,]+(?:\.\d+)?)", txt)
            if m:
                return float(m.group(1).replace(",", ""))
        # Legacy split price
        whole = soup.select_one(".a-price-whole")
        frac = soup.select_one(".a-price-fraction")
        if whole:
            w = re.sub(r"\D", "", whole.get_text())
            f = re.sub(r"\D", "", frac.get_text()) if frac else "00"
            if w:
                return float(f"{w}.{f[:2] or '00'}")
        return None
    except Exception as e:
        print(f"    error: {e}")
        return None


def write_price(product_id: str, new_price: float) -> bool:
    text = DATA_JS.read_text(encoding="utf-8")
    # Update the first `price: N` inside this product's `{ ... }` entry.
    pattern = re.compile(
        r'(\{[^{}]*\bid:\s*"' + re.escape(product_id) + r'"[^{}]*\bprice:\s*)(\d+(?:\.\d+)?)',
        re.DOTALL,
    )
    m = pattern.search(text)
    if not m:
        return False
    new_text = text[: m.end(1)] + (f"{int(new_price)}" if new_price == int(new_price) else f"{new_price}") + text[m.end(2):]
    DATA_JS.write_text(new_text, encoding="utf-8")
    return True


def load_history() -> dict:
    if HISTORY.exists():
        return json.loads(HISTORY.read_text(encoding="utf-8"))
    return {}


def save_history(h: dict):
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(h, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--asin", help="only update this ASIN")
    parser.add_argument("--delay", type=float, default=2.5)
    args = parser.parse_args()

    products = [p for p in read_products() if p.get("asin")]
    if args.asin:
        products = [p for p in products if p["asin"] == args.asin]

    history = load_history()
    today = date.today().isoformat()
    updated = unchanged = failed = 0

    session = requests.Session()
    for i, p in enumerate(products, 1):
        asin = p["asin"]
        pid = p["id"]
        old = p.get("price")
        print(f"[{i}/{len(products)}] {pid} (ASIN {asin}, was ${old}) ... ", end="", flush=True)
        new = fetch_price(asin, session)
        if new is None:
            print("FAILED")
            failed += 1
        else:
            entry = history.setdefault(asin, {"id": pid, "prices": {}})
            entry["prices"][today] = new
            if old is None or abs(new - old) >= 0.01:
                if args.dry_run:
                    print(f"would update -> ${new}")
                else:
                    write_price(pid, new)
                    print(f"updated -> ${new}")
                updated += 1
            else:
                print(f"unchanged (${new})")
                unchanged += 1
        if i < len(products):
            time.sleep(args.delay + random.uniform(0, 1.5))

    if not args.dry_run:
        save_history(history)

    print()
    print(f"Summary: updated={updated}, unchanged={unchanged}, failed={failed}")
    if args.dry_run:
        print("(dry run - no changes written)")


if __name__ == "__main__":
    main()
