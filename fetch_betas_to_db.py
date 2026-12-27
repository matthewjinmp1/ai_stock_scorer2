#!/usr/bin/env python3
"""Each stock's beta (how much it moves with the market, 1 being the same), copied into companies.db
from the Stock Data app's daily Yahoo numbers. No web requests.

Funds and nonsense values are already left out there. A beta saved before stays unless a newer one
replaces it. The server runs this daily (see BETA_REFRESH_DAYS in server.py).
"""
import argparse
import sqlite3
import sys
import time
from pathlib import Path

MIN_FOUND = 5000  # fewer means the store is missing or broken: don't mark the day as done


def create_schema(connection):
    connection.execute(
        "CREATE TABLE IF NOT EXISTS company_betas (ticker TEXT PRIMARY KEY, beta REAL NOT NULL, fetched_at INTEGER NOT NULL)")


def stock_data():
    """The Stock Data app's store (../stock_data), which fetches every stock's numbers each weekday."""
    sys.path.append(str(Path(__file__).resolve().parent.parent / "stock_data"))
    import stockdata
    return stockdata


def save(connection, betas):
    now = int(time.time())
    with connection:
        connection.executemany("INSERT OR REPLACE INTO company_betas VALUES (?, ?, ?)",
                               [(ticker, beta, now) for ticker, beta in betas.items()])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "companies.db"))
    args = parser.parse_args()
    betas = {ticker: row["beta"] for ticker, row in stock_data().quotes(columns=["beta"]).items() if row["beta"] is not None}
    if len(betas) < MIN_FOUND:
        raise SystemExit(f"The Stock Data app has only {len(betas):,} betas.")
    connection = sqlite3.connect(args.db, timeout=30)
    create_schema(connection)
    save(connection, betas)
    print(f"Saved betas for {len(betas):,} stocks.", flush=True)


if __name__ == "__main__":
    main()
