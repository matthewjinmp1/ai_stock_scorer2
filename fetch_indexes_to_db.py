#!/usr/bin/env python3
"""Members and weights of the S&P 500, 400 and 600 and the Russell 2000, saved into companies.db.

The index companies don't publish free member lists, so each index is read from the holdings
file of the iShares ETF that tracks it: four downloads, a couple of seconds apart. An index
whose file can't be read keeps the members saved last time.

The server runs it about once a week (see INDEX_REFRESH_DAYS in server.py).
"""
import argparse
import csv
import re
import sqlite3
import time
from pathlib import Path

from fetch_funds_to_db import fetch

FILE_URL = (
    "https://www.blackrock.com/varnish-api/blk-one01-product-data/product-data/api/v1/get-fund-document"
    "?appType=PRODUCT_PAGE&appSubType=ISHARES&targetSite=us-ishares&locale=en_US&userType=individual"
    "&component=holdings&portfolioId={product}"
)
# code, name, ETF, iShares product number, fewest members a complete file can have
INDEXES = [
    ("^SP500", "S&P 500", "IVV", 239726, 450),
    ("^SP400", "S&P 400", "IJH", 239763, 350),
    ("^SP600", "S&P 600", "IJR", 239774, 540),
    ("^R2000", "Russell 2000", "IWM", 239710, 1500),
]


def create_schema(connection):
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS market_indexes (
            code TEXT PRIMARY KEY, name TEXT NOT NULL, etf TEXT NOT NULL, product INTEGER NOT NULL,
            portfolio_date TEXT NOT NULL, stock_count INTEGER NOT NULL, fetched_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS index_members (
            code TEXT NOT NULL, ticker TEXT NOT NULL, name TEXT NOT NULL,
            value INTEGER NOT NULL, position INTEGER NOT NULL, PRIMARY KEY (code, ticker));
        """
    )


def parse_holdings(text):
    """(date, members) from an iShares holdings file, biggest first. Cash, futures and leftovers
    of bought-out companies (unlisted rights, warrants) are not index members."""
    lines = text.lstrip("\ufeff").splitlines()
    date = next((row[1] for row in csv.reader(lines[:8]) if len(row) > 1 and "as of" in row[0]), "")
    start = next((n for n, line in enumerate(lines) if line.startswith("Ticker,")), None)
    if start is None:
        raise ValueError("no holdings table in the file")
    members = {}
    for row in csv.DictReader(lines[start:]):
        ticker = (row["Ticker"] or "").strip().upper().replace(" ", "-")  # "BF B" is BF-B in the app
        value = re.sub(r"[^\d.]", "", row.get("Market Value") or "")
        if (row.get("Asset Class") != "Equity" or not re.fullmatch(r"[A-Z]+(-[A-Z])?", ticker)
                or (row.get("Exchange") or "").upper().startswith("NO MARKET") or not value or float(value) < 1):
            continue
        member = members.setdefault(ticker, {"ticker": ticker, "name": row["Name"].strip(), "value": 0})
        member["value"] += round(float(value))
    return date, sorted(members.values(), key=lambda member: -member["value"])


def save_index(connection, code, name, etf, product, date, members, fetched_at=None):
    create_schema(connection)
    with connection:
        connection.execute("DELETE FROM index_members WHERE code = ?", (code,))
        connection.execute(
            "INSERT OR REPLACE INTO market_indexes (code, name, etf, product, portfolio_date, stock_count, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (code, name, etf, product, date, len(members), int(fetched_at or time.time())),
        )
        connection.executemany(
            "INSERT INTO index_members (code, ticker, name, value, position) VALUES (?, ?, ?, ?, ?)",
            [(code, m["ticker"], m["name"], m["value"], position) for position, m in enumerate(members, 1)],
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "companies.db"))
    parser.add_argument("--pause", type=float, default=2.0, help="Seconds between downloads.")
    args = parser.parse_args()

    connection = sqlite3.connect(args.db, timeout=30)
    failed = 0
    for number, (code, name, etf, product, fewest) in enumerate(INDEXES):
        if number:
            time.sleep(args.pause)
        try:
            date, members = parse_holdings(fetch(FILE_URL.format(product=product)))
            if len(members) < fewest:
                raise ValueError(f"the file lists only {len(members)} stocks")
            save_index(connection, code, name, etf, product, date, members)
            print(f"{name}: {len(members)} stocks, {date}", flush=True)
        except Exception as exc:
            failed += 1
            print(f"{name}: kept the saved members ({exc})", flush=True)
    if failed:
        raise SystemExit(f"{failed} of {len(INDEXES)} indexes could not be read")


if __name__ == "__main__":
    main()
