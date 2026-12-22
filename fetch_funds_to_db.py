#!/usr/bin/env python3
"""Superinvestor fund holdings from Dataroma, saved into companies.db.

Dataroma lists about 80 well-known funds and what each one owned at the end of the last
quarter (from 13F and fund filings). This script reads the fund list and then every page of
each fund's holdings, one request at a time with pauses (roughly 100 requests, 4 minutes).
A fund whose page can't be read keeps the holdings saved last time.

The server runs it about once a week (see FUND_REFRESH_DAYS in server.py). The data is for
personal use on this Mac: Dataroma does not allow republishing it.
"""
import argparse
import html
import re
import sqlite3
import time
import urllib.request
from pathlib import Path

BASE_URL = "https://www.dataroma.com"
USER_AGENT = "fund-score-viewer/1.0 (personal, low volume)"
MIN_FUNDS = 40  # a shorter list means the page changed or was cut off
MAX_PAGES_PER_FUND = 20


def create_schema(connection):
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS funds (
            code TEXT PRIMARY KEY, name TEXT NOT NULL, period TEXT NOT NULL,
            portfolio_date TEXT NOT NULL, stock_count INTEGER NOT NULL,
            value INTEGER NOT NULL, fetched_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS fund_holdings (
            code TEXT NOT NULL, ticker TEXT NOT NULL, name TEXT NOT NULL,
            value INTEGER NOT NULL, activity TEXT NOT NULL, position INTEGER NOT NULL,
            PRIMARY KEY (code, ticker));
        """
    )


def clean(fragment):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def number(text):
    digits = re.sub(r"[^\d]", "", text or "")
    return int(digits) if digits else 0


def parse_fund_list(page_html):
    """[(code, name)] from the "Superinvestors" page, in page order."""
    funds = {}
    for code, name in re.findall(r'<td class="man">\s*<a href="/m/holdings\.php\?m=([^"&]+)"[^>]*>(.*?)</a>', page_html, re.S):
        funds.setdefault(html.unescape(code), clean(name))
    return list(funds.items())


def parse_holdings(page_html):
    """One page of a fund: its header facts, its rows and how many pages there are."""
    def fact(label):
        match = re.search(rf"{label}:\s*<span>(.*?)</span>", page_html, re.S)
        return clean(match.group(1)) if match else ""

    rows = []
    body = page_html[page_html.find('id="grid"'):]
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
        stock = re.search(r'<td class="stock">\s*<a[^>]*>(.*?)<span>(.*?)</span>', row, re.S)
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if not stock or len(cells) < 7:
            continue
        rows.append({
            "ticker": clean(stock.group(1)).upper(),
            "name": re.sub(r"^-\s*", "", clean(stock.group(2))),
            "activity": clean(cells[3]),
            "value": number(cells[6]),
        })
    pages = [int(page) for page in re.findall(r"holdings\.php\?m=[^\"&]+&(?:amp;)?L=(\d+)", page_html)]
    return {
        "period": fact("Period"), "portfolio_date": fact("Portfolio date"),
        "stock_count": number(fact("No. of stocks")), "value": number(fact("Portfolio value")),
        "rows": rows, "pages": max(pages, default=1),
    }


def fetch(url):
    for attempt in range(1, 4):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read().decode("utf-8", "replace")
        except Exception:
            if attempt == 3:
                raise
            time.sleep(attempt * 5)


def fetch_fund(code, pause):
    url = f"{BASE_URL}/m/holdings.php?m={code}"
    fund = parse_holdings(fetch(url))
    for page in range(2, min(fund["pages"], MAX_PAGES_PER_FUND) + 1):
        time.sleep(pause)
        fund["rows"].extend(parse_holdings(fetch(f"{url}&L={page}"))["rows"])
    # The page states how many stocks there are; a short read must not replace good data.
    if not fund["rows"] or len(fund["rows"]) < fund["stock_count"]:
        raise ValueError(f"read {len(fund['rows'])} of {fund['stock_count']} stocks")
    return fund


def save_fund(connection, code, name, fund, fetched_at=None):
    create_schema(connection)
    merged = {}
    for row in fund["rows"]:
        if row["ticker"] in merged:
            merged[row["ticker"]]["value"] += row["value"]
        else:
            merged[row["ticker"]] = dict(row)
    with connection:
        connection.execute("DELETE FROM fund_holdings WHERE code = ?", (code,))
        connection.execute(
            "INSERT OR REPLACE INTO funds (code, name, period, portfolio_date, stock_count, value, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (code, name, fund["period"], fund["portfolio_date"], len(merged),
             fund["value"] or sum(row["value"] for row in merged.values()), int(fetched_at or time.time())),
        )
        connection.executemany(
            "INSERT INTO fund_holdings (code, ticker, name, value, activity, position) VALUES (?, ?, ?, ?, ?, ?)",
            [(code, row["ticker"], row["name"], row["value"], row["activity"], position)
             for position, row in enumerate(merged.values(), 1)],
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "companies.db"))
    parser.add_argument("--pause", type=float, default=2.0, help="Seconds between requests.")
    args = parser.parse_args()

    started = time.time()
    funds = parse_fund_list(fetch(f"{BASE_URL}/m/managers.php"))
    if len(funds) < MIN_FUNDS:
        raise SystemExit(f"Dataroma's fund list has only {len(funds)} funds; keeping the saved data")
    connection = sqlite3.connect(args.db, timeout=30)
    create_schema(connection)
    failed = []
    for code, name in funds:
        time.sleep(args.pause)
        try:
            fund = fetch_fund(code, args.pause)
            save_fund(connection, code, name, fund)
            print(f"{name}: {len(fund['rows'])} stocks, {fund['period']}", flush=True)
        except Exception as exc:
            failed.append(name)
            print(f"{name}: kept the saved holdings ({exc})", flush=True)
        if len(failed) >= 10 and len(failed) * 2 > funds.index((code, name)) + 1:
            raise SystemExit("Most funds are failing; stopping rather than keep asking")
    # Funds Dataroma no longer follows.
    listed = {code for code, _name in funds}
    with connection:
        for (code,) in connection.execute("SELECT code FROM funds").fetchall():
            if code not in listed:
                connection.execute("DELETE FROM funds WHERE code = ?", (code,))
                connection.execute("DELETE FROM fund_holdings WHERE code = ?", (code,))
    print(f"Saved {len(funds) - len(failed)} of {len(funds)} funds in {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
