#!/usr/bin/env python3
"""Fill in what the whole US stock market returned over each period in fund_returns.json.

    ./add_market_returns.py

Run it after editing a figure or its dates. The market is Vanguard's total US market fund with dividends:
VTI, and VTSMX before VTI began in 2001. Before May 1992 there was no such fund, so those months come
from Kenneth French's series of every US stock weighted by market cap. A return in another currency is
compared with the market in that currency.
"""
import csv
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

RETURNS_PATH = Path(__file__).with_name("fund_returns.json")
FACTORS_URL = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_CSV.zip"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="
# Daily rate against the dollar, and whether it is dollars per unit (EUR, GBP) or units per dollar (CAD).
CURRENCIES = {"CAD": ("DEXCAUS", False), "EUR": ("DEXUSEU", True), "GBP": ("DEXUSUK", True)}


def month_number(date, last=False):
    """Months since year 0. A year alone means its January, or its December for an end date."""
    year, _, month = date.partition("-")
    return int(year) * 12 + int(month or (12 if last else 1)) - 1


def download(url):
    done = subprocess.run(["curl", "-sSfL", "--http1.1", "-m", "90", url], capture_output=True)
    if done.returncode:
        sys.exit(f"Could not download {url}: {done.stderr.decode().strip()}")
    return done.stdout


def fund_months(symbol):
    """{month: a fund's return that month, distributions included}, whole months only."""
    import yfinance
    history = yfinance.Ticker(symbol).history(period="max", auto_adjust=False)
    closes, paid = {}, {}
    for day, row in history.iterrows():
        month = day.year * 12 + day.month - 1
        closes[month] = row["Close"]
        paid[month] = paid.get(month, 0) + row["Dividends"] + row.get("Capital Gains", 0)
    whole = sorted(closes)[1:-1]  # the first month may start late and the newest is still running
    return {month: (closes[month] + paid[month]) / closes[month - 1] - 1 for month in whole}


def market_months():
    """{month: the market's return that month}, as fractions."""
    with zipfile.ZipFile(io.BytesIO(download(FACTORS_URL))) as archive:
        text = archive.read(archive.namelist()[0]).decode("latin-1")
    rows = re.findall(r"^(\d{4})(\d\d),\s*(-?[\d.]+),[^,]*,[^,]*,\s*(-?[\d.]+)", text, re.M)
    months = {int(year) * 12 + int(month) - 1: (float(excess) + float(cash)) / 100 for year, month, excess, cash in rows}
    return {**months, **fund_months("VTSMX"), **fund_months("VTI")}


def currency_months(currency):
    """{month: units of the currency per dollar at the month's end}."""
    series, inverted = CURRENCIES[currency]
    rates = {}
    for row in list(csv.reader(io.StringIO(download(FRED_URL + series).decode())))[1:]:
        if row[1] not in ("", "."):
            rate = float(row[1])
            rates[month_number(row[0][:7])] = 1 / rate if inverted else rate
    return rates


def market_return(months, first, last, rates=None):
    """The market's yearly return in percent from the start of `first` to the end of `last`, or None."""
    if last < first or any(month not in months for month in range(first, last + 1)):
        return None
    growth = 1.0
    for month in range(first, last + 1):
        growth *= 1 + months[month]
    if rates is not None:
        growth *= rates[last] / rates[first - 1]
    return (growth ** (12 / (last - first + 1)) - 1) * 100


def main():
    returns = json.loads(RETURNS_PATH.read_text(encoding="utf-8"))
    figures = [(code, kind, figure) for code, by_kind in returns.items() for kind, figure in by_kind.items()]
    months = market_months()
    rates = {currency: currency_months(currency) for currency in {f.get("currency") for *_x, f in figures} - {None}}
    for code, kind, figure in figures:
        figure.pop("market", None)
        last = month_number(figure["end"], last=True) if figure.get("end") else None
        first = last - 119 if last and kind.startswith("ten") else month_number(figure["start"]) if figure.get("start") else None
        market = market_return(months, first, last, rates.get(figure.get("currency"))) if first and last else None
        if market is None:
            print(f"No comparison for {code} {kind}: its dates are not known")
        else:
            figure["market"] = round(market, 1)
    RETURNS_PATH.write_text(json.dumps(returns, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Compared {sum('market' in figure for *_x, figure in figures)} of {len(figures)} figures")


if __name__ == "__main__":
    main()
