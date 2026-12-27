#!/usr/bin/env python3
"""One sector and one industry for each stock, from Yahoo Finance, saved into companies.db.

Yahoo files every stock under one of 11 sectors and about 145 industries. Asking its screener for
each industry's US-listed stocks covers nearly all of them in roughly 200 requests. Stocks a run has
scored that are still missing (mostly foreign listings) are then looked up one at a time. What was
saved before stays unless a newer answer replaces it.

The server runs it about once a week (see SECTOR_REFRESH_DAYS in server.py).
"""
import argparse
import sqlite3
import time
import warnings
from pathlib import Path

PAGE = 250
MIN_STOCKS = 5000  # fewer means Yahoo is refusing or changed: don't mark the week as done


def create_schema(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS company_sectors (
            ticker TEXT PRIMARY KEY, sector TEXT NOT NULL, industry TEXT NOT NULL, fetched_at INTEGER NOT NULL)"""
    )


def label(industry):
    return industry.replace("—", " - ")


def with_retries(ask, pause):
    for attempt in range(1, 4):
        try:
            return ask()
        except Exception:
            if attempt == 3:
                raise
            time.sleep(pause + attempt * 10)


def screen_industry(yf, industry, pause):
    """US-listed tickers Yahoo files under one industry."""
    query = yf.EquityQuery("and", [yf.EquityQuery("eq", ["region", "us"]), yf.EquityQuery("eq", ["industry", industry])])
    tickers, offset = [], 0
    while True:
        page = with_retries(lambda: yf.screen(query, size=PAGE, offset=offset, sortField="intradaymarketcap", sortAsc=False), pause)
        quotes = page.get("quotes") or []
        tickers += [quote["symbol"] for quote in quotes if quote.get("symbol")]
        offset += PAGE
        time.sleep(pause)
        if not quotes or offset >= int(page.get("total") or 0):
            return tickers


def save(connection, rows):
    with connection:
        connection.executemany("INSERT OR REPLACE INTO company_sectors VALUES (?, ?, ?, ?)", rows)


def scored_without_sector(connection):
    return [row[0] for row in connection.execute(
        "SELECT DISTINCT ticker FROM scoring_results WHERE ticker NOT IN (SELECT ticker FROM company_sectors) ORDER BY ticker")]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "companies.db"))
    parser.add_argument("--pause", type=float, default=0.7, help="Seconds between requests.")
    parser.add_argument("--missing-only", action="store_true", help="Only look up scored stocks that have no sector yet.")
    args = parser.parse_args()
    warnings.filterwarnings("ignore")
    import yfinance as yf
    from yfinance.const import EQUITY_SCREENER_EQ_MAP

    connection = sqlite3.connect(args.db, timeout=30)
    create_schema(connection)
    started, found = time.time(), 0
    if not args.missing_only:
        for sector, industries in sorted(EQUITY_SCREENER_EQ_MAP["industry"].items()):
            for industry in sorted(industries):
                tickers = screen_industry(yf, industry, args.pause)
                save(connection, [(ticker, sector, label(industry), int(time.time())) for ticker in tickers])
                found += len(tickers)
            print(f"{sector}: {found:,} stocks so far, {time.time() - started:.0f}s", flush=True)
        if found < MIN_STOCKS:
            raise SystemExit(f"Yahoo listed only {found:,} stocks.")
    unknown = []
    for ticker in scored_without_sector(connection):
        try:
            info = yf.Ticker(ticker).info or {}
        except Exception as exc:
            info = {}
            print(f"  {ticker}: {str(exc)[:120]}", flush=True)
        if info.get("sector") and info.get("industry"):
            save(connection, [(ticker, info["sector"], label(info["industry"]).replace(" -  - ", " - "), int(time.time()))])
        else:
            unknown.append(ticker)
        time.sleep(args.pause)
    print(f"Saved in {time.time() - started:.0f}s. No sector for {len(unknown)} scored stocks: {', '.join(unknown[:40])}", flush=True)


if __name__ == "__main__":
    main()
