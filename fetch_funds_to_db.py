#!/usr/bin/env python3
"""Superinvestor fund holdings from Dataroma, saved into companies.db.

Dataroma lists about 80 well-known funds and what each one owned at the end of the last
quarter (from 13F and fund filings). This script reads the fund list and then every page of
each fund's holdings, one request at a time with pauses (roughly 100 requests, 4 minutes).
A fund whose page can't be read keeps the holdings saved last time.

Each fund also has a history page with its 20 biggest holdings every quarter back to 2006 at
most. It only changes when a new quarter is out, so it is read once a quarter (one request per
fund). `--history` fills in missing histories without reading the holdings again.

Managers Dataroma does not follow are listed in EXTRA_FUNDS and read from Blarkad's copies of
their 13F filings instead: two requests a week each, plus one per past quarter the first time.
`--fund CODE` reads one fund only.

The server runs it about once a week (see FUND_REFRESH_DAYS in server.py). The data is for
personal use on this Mac: Dataroma does not allow republishing it.
"""
import argparse
import datetime
import html
import json
import re
import sqlite3
import time
import urllib.request
from pathlib import Path

BASE_URL = "https://www.dataroma.com"
USER_AGENT = "fund-score-viewer/1.0 (personal, low volume)"
MIN_FUNDS = 40  # a shorter list means the page changed or was cut off
MAX_PAGES_PER_FUND = 20
HISTORY_STOCKS = 20  # Dataroma's history has the 20 biggest holdings, so the others keep as many

BLARKAD_URL = "https://blarkad.com"
# code: (name, the manager's page on Blarkad)
EXTRA_FUNDS = {
    "TANDEM": ("Tandem Investment Advisors", "0001694284-tandem-investment-advisors-inc"),
}
# Stocks Blarkad gives no ticker for, by CUSIP.
CUSIP_TICKERS = {"G84720104": "STE", "976657106": "WEC", "38259P706": "GOOG", "38259P508": "GOOGL"}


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
        CREATE TABLE IF NOT EXISTS fund_history (
            code TEXT NOT NULL, quarter TEXT NOT NULL, ticker TEXT NOT NULL, name TEXT NOT NULL,
            weight REAL NOT NULL, PRIMARY KEY (code, quarter, ticker)) WITHOUT ROWID;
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


def parse_history(page_html):
    """{"2026-Q3": {ticker: (name, percent of the portfolio)}} for the 20 biggest holdings of each quarter."""
    quarters = {}
    body = page_html[page_html.find('id="grid"'):]
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
        period = re.match(r'\s*<td class="period">\s*(\d{4})\D*?Q([1-4])\s*</td>', row, re.S)
        if not period:
            continue
        stocks = {}
        for ticker, name, weight in re.findall(
                r'<a href="/m/stock\.php\?sym=[^"]*"[^>]*>(.*?)</a>\s*<div><b>(.*?)</b>.*?([\d.]+)% of portfolio', row, re.S):
            ticker = clean(ticker).upper()
            stocks[ticker] = (clean(name), stocks.get(ticker, ("", 0))[1] + float(weight))
        if stocks:
            quarters[f"{period.group(1)}-Q{period.group(2)}"] = stocks
    return quarters


def parse_filings(page_html):
    """A manager's quarterly filings on Blarkad, newest first."""
    filings = {}
    for link, row in re.findall(r'<tr data-href="/13f/(\d+)[^"]*">(.*?)</tr>', page_html, re.S):
        date = re.search(r'data-order="(\d{4}-\d\d-\d\d)"', row)
        cells = [clean(cell) for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if date and len(cells) >= 5 and cells[4] == "13F-HR":  # amendments may list only what changed
            filings.setdefault(cells[0], {
                "id": link, "period": cells[0], "value": number(cells[3]) * 1000,
                "portfolio_date": datetime.date.fromisoformat(date.group(1)).strftime("%d %b %Y"),
            })
    return sorted(filings.values(), key=lambda filing: quarter_of(filing["period"]), reverse=True)


def parse_filing(text):
    """The stocks in one Blarkad filing, biggest first. Stocks sold that quarter are listed there at 0."""
    rows = []
    for name, ticker, _sector, _industry, _class, cusip, value, _weight, _shares, change, percent, *_rest in json.loads(text)["data"]:
        if not value:
            continue
        activity = "" if not change else "Buy" if percent is None else f"{'Add' if change > 0 else 'Reduce'} {abs(percent):.2f}%"
        rows.append({"ticker": (ticker or CUSIP_TICKERS.get(cusip) or cusip).upper(), "name": clean(name),
                     "activity": activity, "value": value * 1000})
    return sorted(rows, key=lambda row: -row["value"])


def fetch_filings(code):
    filings = parse_filings(fetch(f"{BLARKAD_URL}/manager/{EXTRA_FUNDS[code][1]}"))
    if not filings:
        raise ValueError("no filings on its page")
    return filings


def fetch_filing(filing, pause):
    time.sleep(pause)
    rows = parse_filing(fetch(f"{BLARKAD_URL}/data/13f/{filing['id']}?v=3"))
    # A short read must not replace good data.
    total = sum(row["value"] for row in rows)
    if not rows or abs(total - filing["value"]) > filing["value"] * 0.02:
        raise ValueError(f"{filing['period']} adds up to ${total:,}, not ${filing['value']:,}")
    return rows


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
    if code in EXTRA_FUNDS:
        newest = fetch_filings(code)[0]
        return {**newest, "rows": fetch_filing(newest, pause)}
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


def quarter_of(period):
    """Dataroma's "Q3 2026" as "2026-Q3", which sorts by date."""
    match = re.search(r"Q([1-4])\s+(\d{4})", period or "")
    return f"{match.group(2)}-Q{match.group(1)}" if match else None


def fetch_extra_history(connection, code, pause):
    """The quarters of an EXTRA_FUNDS manager that are not saved yet, shaped like parse_history's."""
    saved = {row[0] for row in connection.execute("SELECT DISTINCT quarter FROM fund_history WHERE code = ?", (code,))}
    quarters = {}
    for filing in fetch_filings(code):
        if quarter_of(filing["period"]) in saved:
            continue
        rows = fetch_filing(filing, pause)
        total = sum(row["value"] for row in rows)
        quarters[quarter_of(filing["period"])] = {
            row["ticker"]: (row["name"], round(100 * row["value"] / total, 2)) for row in rows[:HISTORY_STOCKS]}
    return quarters


def refresh_history(connection, code, period, pause=0):
    """Read a fund's history if the newest saved quarter is behind its holdings. True if it was read."""
    newest = connection.execute("SELECT MAX(quarter) FROM fund_history WHERE code = ?", (code,)).fetchone()[0]
    if newest and newest >= (quarter_of(period) or ""):
        return False
    quarters = (fetch_extra_history(connection, code, pause) if code in EXTRA_FUNDS
                else parse_history(fetch(f"{BASE_URL}/m/hist/p_hist.php?f={code}")))
    if not quarters:
        raise ValueError("no quarters on its history page")
    # Quarters are only added or updated, so one the page drops later stays.
    with connection:
        for quarter, stocks in quarters.items():
            connection.execute("DELETE FROM fund_history WHERE code = ? AND quarter = ?", (code, quarter))
            connection.executemany("INSERT INTO fund_history (code, quarter, ticker, name, weight) VALUES (?, ?, ?, ?, ?)",
                                   [(code, quarter, ticker, name, weight) for ticker, (name, weight) in stocks.items()])
    return True


def refresh_histories(connection, pause):
    """Fill in every fund's history that is behind; stops early if the site stops answering."""
    failures = read = 0
    for code, name, period in connection.execute("SELECT code, name, period FROM funds ORDER BY name").fetchall():
        try:
            if not refresh_history(connection, code, period, pause):
                continue
            read += 1
            failures = 0
        except Exception as exc:
            failures += 1
            print(f"{name}: no history ({exc})", flush=True)
            if failures >= 5:
                print("Five in a row failed; stopping rather than keep asking", flush=True)
                break
        time.sleep(pause)
    print(f"Read the history of {read} funds", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=str(Path(__file__).resolve().parent / "companies.db"))
    parser.add_argument("--pause", type=float, default=2.0, help="Seconds between requests.")
    parser.add_argument("--history", action="store_true", help="Only fill in missing quarterly histories.")
    parser.add_argument("--fund", metavar="CODE", choices=sorted(EXTRA_FUNDS), help="Only read this fund (one of EXTRA_FUNDS).")
    args = parser.parse_args()

    started = time.time()
    if args.history:
        connection = sqlite3.connect(args.db, timeout=30)
        create_schema(connection)
        refresh_histories(connection, args.pause)
        return
    if args.fund:
        connection = sqlite3.connect(args.db, timeout=30)
        fund = fetch_fund(args.fund, args.pause)
        save_fund(connection, args.fund, EXTRA_FUNDS[args.fund][0], fund)
        time.sleep(args.pause)
        refresh_history(connection, args.fund, fund["period"], args.pause)
        print(f"{EXTRA_FUNDS[args.fund][0]}: {len(fund['rows'])} stocks, {fund['period']}")
        return
    funds = parse_fund_list(fetch(f"{BASE_URL}/m/managers.php"))
    if len(funds) < MIN_FUNDS:
        raise SystemExit(f"Dataroma's fund list has only {len(funds)} funds; keeping the saved data")
    funds += [(code, name) for code, (name, _page) in EXTRA_FUNDS.items()]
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
    # Funds Dataroma no longer follows (the extra ones are in the list).
    listed = {code for code, _name in funds}
    with connection:
        for (code,) in connection.execute("SELECT code FROM funds").fetchall():
            if code not in listed:
                connection.execute("DELETE FROM funds WHERE code = ?", (code,))
                connection.execute("DELETE FROM fund_holdings WHERE code = ?", (code,))
                connection.execute("DELETE FROM fund_history WHERE code = ?", (code,))
    refresh_histories(connection, args.pause)
    print(f"Saved {len(funds) - len(failed)} of {len(funds)} funds in {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
