#!/usr/bin/env python3
"""Industry tags from CompaniesMarketCap's category rankings.

CompaniesMarketCap has no single industry field. Instead it tags companies with
categories (Semiconductors, Banks, Software, AI ...), each with its own ranking
page of 100 companies per page. This script reads every page of every category,
paced, and saves which categories each ticker belongs to. Nothing is written
unless every category was read, so a failed run keeps the previous tags.

The server runs it about once a week (see INDUSTRY_REFRESH_DAYS in server.py).
"""
import argparse
import html
import re
import sqlite3
import time
from pathlib import Path

from server import _fetch_html

BASE_URL = "https://companiesmarketcap.com"
MAX_PAGES_PER_CATEGORY = 80

# (slug, label, ranking path). Countries, indexes and ETF lists are not industries.
CATEGORIES = [
    ("aircraft-manufacturers", "Aircraft Manufacturers", "/aircraft-manufacturers/largest-aircraft-manufacturers-by-market-cap/"),
    ("airlines", "Airlines", "/airlines/largest-airlines-by-market-cap/"),
    ("airports", "Airports", "/airports/largest-airport-operating-companies-by-market-cap/"),
    ("alcoholic-beverages", "Alcoholic Beverages", "/alcoholic-beverages/largest-alcoholic-beverage-companies-by-market-cap/"),
    ("artificial-intelligence", "AI", "/artificial-intelligence/largest-ai-companies-by-marketcap/"),
    ("automakers", "Automakers", "/automakers/largest-automakers-by-market-cap/"),
    ("autonomous-driving", "Autonomous Driving", "/autonomous-driving/largest-autonomous-driving-companies-by-market-cap/"),
    ("banks", "Banks", "/banks/largest-banks-by-market-cap/"),
    ("beverages", "Beverages", "/beverages/largest-beverage-companies-by-market-cap/"),
    ("chemicals", "Chemicals", "/chemicals/largest-chemical-companies-by-market-cap/"),
    ("clothing", "Clothing", "/clothing/largest-clothing-companies-by-market-cap/"),
    ("construction", "Construction", "/construction/largest-construction-companies-by-market-cap/"),
    ("delivery-services", "Courier Services", "/delivery-services/largest-delivery-companies-by-market-cap/"),
    ("e-commerce", "E-Commerce", "/e-commerce/largest-e-commerce-companies-by-market-cap/"),
    ("electricity", "Electricity", "/electricity/largest-electricity-companies-by-market-cap/"),
    ("electronics", "Electronics", "/electronics/largest-electronic-manufacturing-by-market-cap/"),
    ("financial-services", "Financial Services", "/financial-services/largest-financial-service-companies-by-market-cap/"),
    ("food", "Food", "/food/largest-food-companies-by-market-cap/"),
    ("healthcare", "Healthcare", "/healthcare/largest-healthcare-companies-by-market-cap/"),
    ("hotels", "Hotels", "/hotels/largest-hotel-companies-by-market-cap/"),
    ("insurance", "Insurance", "/insurance/largest-insurance-companies-by-market-cap/"),
    ("internet", "Internet", "/internet/largest-internet-companies-by-market-cap/"),
    ("investment", "Investment", "/investment/largest-investment-companies-by-market-cap/"),
    ("media-press", "Media & Press", "/media-press/largest-media-and-press-companies-by-market-cap/"),
    ("mining", "Mining", "/mining/largest-mining-companies-by-market-cap/"),
    ("oil-gas", "Oil & Gas", "/oil-gas/largest-oil-and-gas-companies-by-market-cap/"),
    ("pharmaceuticals", "Pharmaceuticals", "/pharmaceuticals/largest-pharmaceutical-companies-by-market-cap/"),
    ("ports", "Ports", "/ports/largest-port-operating-companies-by-market-cap/"),
    ("professional-services", "Professional Services", "/professional-services/largest-professional-service-companies-by-market-cap/"),
    ("railways", "Railways", "/railways/largest-railways-companies-by-market-cap/"),
    ("real-estate", "Real Estate", "/real-estate/largest-real-estate-companies-by-market-cap/"),
    ("restaurant-chains", "Restaurants", "/restaurant-chains/largest-restaurant-chain-companies-by-market-cap/"),
    ("retail", "Retail", "/retail/largest-retail-companies-by-market-cap/"),
    ("semiconductors", "Semiconductors", "/semiconductors/largest-semiconductor-companies-by-market-cap/"),
    ("software", "Software", "/software/largest-software-companies-by-market-cap/"),
    ("tech", "Tech", "/tech/largest-tech-companies-by-market-cap/"),
    ("tech-hardware", "Tech Hardware", "/tech-hardware/largest-tech-hardware-companies-by-market-cap/"),
    ("telecommunication", "Telecom", "/telecommunication/largest-telecommunication-companies-by-market-cap/"),
    ("tobacco", "Tobacco", "/tobacco/largest-tobacco-companies-by-market-cap/"),
    ("video-games", "Video Games", "/video-games/largest-video-game-companies-by-market-cap/"),
]


def create_schema(connection):
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS industry_categories (
            category TEXT PRIMARY KEY,
            label TEXT NOT NULL,
            company_count INTEGER NOT NULL,
            fetched_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS company_industries (
            ticker TEXT NOT NULL,
            category TEXT NOT NULL,
            PRIMARY KEY (ticker, category)
        );
        CREATE INDEX IF NOT EXISTS company_industries_category ON company_industries(category);
        """
    )


def parse_category_tickers(page_html):
    """Tickers on one category ranking page, in page order."""
    tickers = []
    for code in re.findall(r'<div[^>]*class="[^"]*company-code[^"]*"[^>]*>(.*?)</div>', page_html, re.I | re.S):
        code = re.sub(r'<span[^>]*class="[^"]*rank[^"]*"[^>]*>.*?</span>', "", code, flags=re.I | re.S)
        ticker = html.unescape(re.sub(r"<[^>]+>", "", code)).strip()
        if ticker and ticker not in tickers:
            tickers.append(ticker)
    return tickers


def page_url(path, page):
    return f"{BASE_URL}{path}" if page <= 1 else f"{BASE_URL}{path}?page={page}"


def fetch_with_retries(url):
    for attempt in range(1, 4):
        try:
            return _fetch_html(url)
        except Exception:
            if attempt == 3:
                raise
            time.sleep(attempt * 2)


def fetch_category(path, pause, log=print):
    """Every ticker in a category, paging until a page adds nothing new."""
    tickers = []
    seen = set()
    for page in range(1, MAX_PAGES_PER_CATEGORY + 1):
        if page > 1:
            time.sleep(pause)
        found = parse_category_tickers(fetch_with_retries(page_url(path, page)))
        new = [ticker for ticker in found if ticker not in seen]
        if not new:
            break
        tickers.extend(new)
        seen.update(new)
        if len(found) < 100:
            break  # a short page is the last one
    return tickers


def fetch_all(pause, log=print):
    results = {}
    for index, (slug, label, path) in enumerate(CATEGORIES):
        if index:
            time.sleep(pause)
        tickers = fetch_category(path, pause, log)
        if not tickers:
            raise ValueError(f"No companies found for category {label}")
        results[slug] = (label, tickers)
        log(f"{label}: {len(tickers):,} companies", flush=True)
    return results


def save(connection, results, fetched_at=None):
    fetched_at = fetched_at or int(time.time())
    create_schema(connection)
    with connection:
        connection.execute("DELETE FROM company_industries")
        connection.execute("DELETE FROM industry_categories")
        for slug, (label, tickers) in results.items():
            connection.execute(
                "INSERT INTO industry_categories (category, label, company_count, fetched_at) VALUES (?, ?, ?, ?)",
                (slug, label, len(tickers), fetched_at),
            )
            connection.executemany(
                "INSERT OR IGNORE INTO company_industries (ticker, category) VALUES (?, ?)",
                [(ticker, slug) for ticker in tickers],
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "companies.db"))
    parser.add_argument("--pause", type=float, default=1.5, help="Seconds between requests.")
    args = parser.parse_args()

    started = time.time()
    results = fetch_all(args.pause, log=print)
    with sqlite3.connect(args.db, timeout=30) as connection:
        save(connection, results)
        tagged = connection.execute(
            "SELECT COUNT(DISTINCT company_industries.ticker) FROM company_industries "
            "JOIN companies ON companies.ticker = company_industries.ticker"
        ).fetchone()[0]
    print(f"Saved {len(results)} categories in {time.time() - started:.0f}s; {tagged:,} listed companies tagged")


if __name__ == "__main__":
    main()
