#!/usr/bin/env python3
"""Each stock's beta (how much it moves with the market, 1 being the same), from Yahoo Finance,
saved into companies.db.

Yahoo's quote service takes hundreds of tickers in one request, so every stock the app knows takes
a few dozen requests. A beta saved before stays unless a newer answer replaces it.

The server runs it about once a week (see BETA_REFRESH_DAYS in server.py).
"""
import argparse
import sqlite3
import time
from pathlib import Path

URL = "https://query1.finance.yahoo.com/v7/finance/quote"
BATCH = 400
HIGHEST = 10  # Yahoo gives some tiny stocks nonsense such as -517,833, which would swamp a weighted average
MIN_FOUND = 0.3  # a smaller share means Yahoo is refusing or changed: don't mark the week as done


def create_schema(connection):
    connection.execute(
        "CREATE TABLE IF NOT EXISTS company_betas (ticker TEXT PRIMARY KEY, beta REAL NOT NULL, fetched_at INTEGER NOT NULL)")


def wanted_tickers(connection):
    """Every stock in the app, written Yahoo's way: companies, scored stocks, fund holdings and index members."""
    found = set()
    for table in ("companies", "scoring_results"):
        found.update(str(row[0] or "").strip().upper() for row in connection.execute(f"SELECT DISTINCT ticker FROM {table}"))
    # Companies already come Yahoo's way (BRK-B, 7203.T). Funds hold US listings, so a dot there is a share class.
    for table in ("fund_holdings", "index_members"):
        try:
            found.update(str(row[0] or "").strip().upper().replace(".", "-").replace("/", "-")
                         for row in connection.execute(f"SELECT DISTINCT ticker FROM {table}"))
        except sqlite3.OperationalError:
            pass  # not downloaded yet
    return sorted(ticker for ticker in found if ticker and "," not in ticker and " " not in ticker)


def betas_from(payload):
    """{ticker: beta} from one answer. ETFs are left out: Yahoo measures those against their own
    benchmark, so a bond fund gets 0.99."""
    betas = {}
    for quote in payload["quoteResponse"]["result"]:
        beta = quote.get("beta")
        if quote.get("quoteType") == "EQUITY" and isinstance(beta, (int, float)) and abs(beta) <= HIGHEST:
            betas[quote["symbol"].upper()] = float(beta)
    return betas


def with_retries(ask, pause):
    for attempt in range(1, 4):
        try:
            return ask()
        except Exception:
            if attempt == 3:
                raise
            time.sleep(pause + attempt * 10)


def save(connection, betas):
    now = int(time.time())
    with connection:
        connection.executemany("INSERT OR REPLACE INTO company_betas VALUES (?, ?, ?)",
                               [(ticker, beta, now) for ticker, beta in betas.items()])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "companies.db"))
    parser.add_argument("--pause", type=float, default=2.0, help="Seconds between requests.")
    args = parser.parse_args()
    from yfinance.data import YfData

    connection = sqlite3.connect(args.db, timeout=30)
    create_schema(connection)
    tickers, betas = wanted_tickers(connection), {}
    for start in range(0, len(tickers), BATCH):
        if start:
            time.sleep(args.pause)
        batch = ",".join(tickers[start:start + BATCH])
        betas.update(betas_from(with_retries(
            lambda: YfData().get_raw_json(URL, params={"symbols": batch, "fields": "beta"}), args.pause)))
    if len(betas) < MIN_FOUND * len(tickers):
        raise SystemExit(f"Yahoo gave a beta for only {len(betas):,} of {len(tickers):,} stocks.")
    save(connection, betas)
    print(f"Saved betas for {len(betas):,} of {len(tickers):,} stocks.", flush=True)


if __name__ == "__main__":
    main()
