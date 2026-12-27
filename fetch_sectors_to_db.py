#!/usr/bin/env python3
"""One sector and one industry for each stock, copied into companies.db from the Stock Data app's daily
Yahoo numbers. No web requests.

Yahoo files every stock under one of 11 sectors and about 145 industries. What was saved before stays
unless a newer answer replaces it. The server runs this daily (see SECTOR_REFRESH_DAYS in server.py).
"""
import argparse
import sqlite3
import time
from pathlib import Path

from fetch_betas_to_db import stock_data

MIN_STOCKS = 5000  # fewer means the store is missing or broken: don't mark the day as done


def create_schema(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS company_sectors (
            ticker TEXT PRIMARY KEY, sector TEXT NOT NULL, industry TEXT NOT NULL, fetched_at INTEGER NOT NULL)"""
    )


def label(industry):
    return industry.replace("—", " - ")


def save(connection, rows):
    with connection:
        connection.executemany("INSERT OR REPLACE INTO company_sectors VALUES (?, ?, ?, ?)", rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "companies.db"))
    args = parser.parse_args()
    now = int(time.time())
    rows = [(ticker, row["sector"], label(row["industry"]), now)
            for ticker, row in stock_data().quotes(columns=["sector", "industry"]).items() if row["sector"] and row["industry"]]
    if len(rows) < MIN_STOCKS:
        raise SystemExit(f"The Stock Data app has sectors for only {len(rows):,} stocks.")
    connection = sqlite3.connect(args.db, timeout=30)
    create_schema(connection)
    save(connection, rows)
    print(f"Saved the sector and industry of {len(rows):,} stocks.", flush=True)


if __name__ == "__main__":
    main()
