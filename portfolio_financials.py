"""A portfolio's combined financials, from the shared SEC store in the SEC Financials app
(../sec_financials/bulk.py). Reads that app's saved data only: no web requests.

Two ways to add companies up:
- "share": what the portfolio owns. Each company counts by weight / market cap, so the totals are the
  revenue, profit and so on behind each $1 invested.
- "whole": every company in full, as if they were one big company.

Many companies leave out a line (banks have no gross profit, some never split out SG&A). Their part is
estimated: their revenue (or total assets) times the average margin of the holdings in their sector
that do report it, or of all of them when fewer than three do. Operating income comes from the
company's own pretax income instead. So every line covers the same
companies, and a line divided by revenue is its margin. Each cell says how much of it is estimated.

Growth and valuation ratios use reported numbers only, from companies that have both, so a company that
listed last year can't distort them."""
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

SEC_APP = Path(__file__).resolve().parent.parent / "sec_financials"

STATEMENTS = {
    "income": [
        ("revenue", "Revenue"), ("costOfRevenue", "Cost of revenue"), ("grossProfit", "Gross profit"), ("rnd", "R&D"), ("sga", "SG&A"),
        ("operatingIncome", "Operating income"), ("interestExpense", "Interest expense"), ("pretaxIncome", "Pretax income"),
        ("incomeTax", "Income tax"), ("netIncome", "Net income")],
    "balance": [
        ("cash", "Cash & short-term investments"), ("currentAssets", "Current assets"), ("ppe", "Property & equipment"),
        ("goodwill", "Goodwill"), ("totalAssets", "Total assets"), ("currentLiabilities", "Current liabilities"), ("debt", "Debt"),
        ("totalLiabilities", "Total liabilities"), ("equity", "Shareholders' equity")],
    "cashflow": [
        ("operatingCashFlow", "Operating cash flow"), ("depreciation", "Depreciation & amortization"),
        ("sbc", "Stock-based compensation"), ("capex", "Capex"), ("freeCashFlow", "Free cash flow"),
        ("dividends", "Dividends"), ("buybacks", "Buybacks"), ("shareholderPayments", "Dividends + buybacks"),
        ("investingCashFlow", "Investing cash flow"), ("financingCashFlow", "Financing cash flow")],
}
LINES = [line for lines in STATEMENTS.values() for line in lines]
MARGIN_OF = {"income": "revenue", "balance": "totalAssets", "cashflow": "revenue"}  # what each line is a percent of
RETURN_ON_EQUITY = ("returnOnEquity", "Return on equity", "netIncome", "equity")  # under equity, on the balance sheet
MULTIPLES = [("ps", "revenue"), ("pe", "netIncome"), ("pfcf", "freeCashFlow")]
MARGIN_BASE = {key: MARGIN_OF[statement] for statement, items in STATEMENTS.items() for key, _ in items}
SECTOR_MINIMUM = 3  # reporting companies a sector needs for an average of its own
COMPANIES_DB = Path(__file__).resolve().parent / "companies.db"
YIELDS = [("dividendYield", "dividends"), ("buybackYield", "buybacks")]


def sec_store():
    if str(SEC_APP) not in sys.path:
        sys.path.append(str(SEC_APP))
    import bulk
    return bulk


OPTIONAL = ("dividends", "buybacks", "rnd", "longTermDebt", "shortTermDebt", "shortTermInvestments")


def tidy(values, *earlier):
    """The lines above from one company's figures. A company that files its statements without a
    dividend, buyback, R&D or debt line has none, which counts as zero, unless it reported one in the
    earlier figures: then the number is missing, not zero."""
    values = dict(values or {})
    lost = {key for key in OPTIONAL if key not in values and any(period.get(key) for period in earlier)}
    if "operatingCashFlow" in values:
        for key in ("dividends", "buybacks", "rnd"):
            if key not in lost:
                values.setdefault(key, 0)
    if "costOfRevenue" not in values and "revenue" in values and "grossProfit" in values:
        values["costOfRevenue"] = values["revenue"] - values["grossProfit"]
    values.pop("shareholderPayments", None)
    if "dividends" in values and "buybacks" in values:
        values["shareholderPayments"] = values["dividends"] + values["buybacks"]
    if "shortTermInvestments" in lost:
        values.pop("cash", None)
    if "cash" in values:
        values["cash"] += values.get("shortTermInvestments", 0)
    if "totalAssets" in values and not lost & {"longTermDebt", "shortTermDebt"}:
        values["debt"] = values.get("longTermDebt", 0) + values.get("shortTermDebt", 0)
    return {key: values[key] for key, _ in LINES if key in values}


def periods_of(summary):
    years = summary["years"]
    of = lambda year: years.get(str(year), {})
    last = max(map(int, years), default=0)
    return {**{year: tidy(values, of(int(year) - 1), of(int(year) - 2)) for year, values in years.items()},
            "ttm": tidy(summary["ttm"], summary["prior"], of(last)), "prior": tidy(summary["prior"], of(last), of(last - 1))}


def saved_sectors(tickers):
    """{ticker: sector} from the scorer's database; empty when it can't be read."""
    try:
        with closing(sqlite3.connect(f"file:{COMPANIES_DB}?mode=ro", uri=True, timeout=10)) as connection:
            return dict(connection.execute(
                f"SELECT ticker, sector FROM company_sectors WHERE ticker IN ({','.join('?' * len(tickers))})", tickers))
    except sqlite3.Error:
        return {}


def combine(holdings, store=None, sectors=None):
    """holdings: [{"ticker", "portfolio_weight" (percent), "market_cap_value"}]."""
    if not isinstance(holdings, list) or not holdings:
        raise ValueError("No holdings were given.")
    if sectors is None:
        sectors = {} if store else saved_sectors([str(holding.get("ticker") or "") for holding in holdings])
    store = store or sec_store()
    found = store.summaries([str(holding.get("ticker") or "") for holding in holdings])
    rows, missing, seen = [], [], set()
    total_weight = sum(float(holding.get("portfolio_weight") or 0) for holding in holdings)
    for holding in holdings:
        ticker, cap = str(holding.get("ticker") or ""), float(holding.get("market_cap_value") or 0)
        weight = float(holding.get("portfolio_weight") or 0) / total_weight if total_weight else 0
        summary = found.get(ticker)
        if not summary or not summary["ttm"] or summary["currency"] != "USD" or cap <= 0:
            missing.append({"ticker": ticker, "weight": weight * 100, "reason": (
                "reports in " + summary["currency"] if summary and summary["currency"] != "USD" else "no SEC figures yet")})
            continue
        rows.append({
            "weight": weight, "share": weight / cap, "cap": cap,
            # Two share classes of one company are one company when adding whole companies up.
            "whole": 0 if summary["cik"] in seen else 1,
            "periods": periods_of(summary), "sector": sectors.get(ticker),
        })
        seen.add(summary["cik"])
    years = sorted({year for row in rows for year in row["periods"] if year.isdigit()})
    return {
        "lines": _lines(), "years": years, "holdings": len(holdings), "covered": len(rows),
        "coveredWeight": sum(row["weight"] for row in rows) * 100,
        "missing": sorted(missing, key=lambda item: -item["weight"]), "fetchedAt": store.fetched_at(),
        "bases": {basis: _totals(rows, years, basis) for basis in ("share", "whole")},
    }


def _lines():
    lines = []
    for statement, items in STATEMENTS.items():
        for key, label in items:
            lines.append({"key": key, "label": label, "kind": "money", "statement": statement})
            if key == "equity":
                lines.append({"key": RETURN_ON_EQUITY[0], "label": RETURN_ON_EQUITY[1], "kind": "percent", "statement": statement})
    return lines


def estimates(rows, period, basis):
    """[{line: amount}] for each row: the lines it doesn't report in this period, estimated from the
    average margin of its sector's reporters (see the top of the file)."""
    known = [row["periods"].get(period, {}) for row in rows]
    filled = [{} for _ in rows]
    for key, _ in LINES:
        base = MARGIN_BASE[key]
        if key == base:
            continue
        reporters = [(row["sector"], row[basis], have[key], have[base]) for row, have in zip(rows, known) if key in have and have.get(base, 0) > 0]
        margins = {}
        for sector in {row["sector"] for row in rows}:
            peers = [item for item in reporters if sector and item[0] == sector]
            peers = peers if len(peers) >= SECTOR_MINIMUM else reporters
            total = sum(f * b for _, f, _, b in peers)
            margins[sector] = sum(f * a for _, f, a, _ in peers) / total if total else None
        for row, have, fill in zip(rows, known, filled):
            if key not in have and have.get(base, 0) > 0 and margins[row["sector"]] is not None:
                fill[key] = have[base] * margins[row["sector"]]
    # Lines that follow from others are worked out from them, so the statement still adds up.
    for row, have, fill in zip(rows, known, filled):
        # Its own pretax income says more about a company's operating income than its peers' margins do
        # (a bank isn't Visa). Interest comes on top, except at financial companies, where it's a running cost.
        if "operatingIncome" in fill and "pretaxIncome" in have:
            fill["operatingIncome"] = have["pretaxIncome"] + (0 if row["sector"] == "Financial Services" else have.get("interestExpense", 0))
        every = {**fill, **have}
        for key, first, sign, second in (("grossProfit", "revenue", -1, "costOfRevenue"), ("freeCashFlow", "operatingCashFlow", -1, "capex"),
                                         ("shareholderPayments", "dividends", 1, "buybacks")):
            if key in fill and first in every and second in every:
                fill[key] = every[first] + sign * every[second]
    return filled


def _totals(rows, years, basis):
    def pair(period, first, other_period, second):
        """Both sums over the companies that have both numbers."""
        both = [(row[basis], row["periods"].get(period, {}).get(first), row["periods"].get(other_period, {}).get(second)) for row in rows]
        both = [item for item in both if item[1] is not None and item[2] is not None]
        return sum(f * a for f, a, _ in both), sum(f * b for f, _, b in both)

    before = {year: str(int(year) - 1) for year in years}
    before["ttm"] = "prior"
    periods = {}
    for period in [*years, "ttm"]:
        cells, filled = {}, estimates(rows, period, basis)
        for key, _ in LINES:
            have = [row for row in rows if key in row["periods"].get(period, {})]
            if not have:
                continue
            now, then = pair(period, key, before[period], key)
            reported = [row[basis] * row["periods"][period][key] for row in have]
            guessed = [row[basis] * fill[key] for row, fill in zip(rows, filled) if key in fill]
            size, base = sum(map(abs, reported + guessed)), MARGIN_BASE[key]
            # Every company with revenue is in both sums now; one without any can't be in a margin.
            part = sum(guessed) + sum(row[basis] * row["periods"][period][key] for row in have if base in row["periods"][period])
            whole = sum(row[basis] * row["periods"].get(period, {}).get(base, 0) for row in rows)
            cells[key] = {"value": sum(reported) + sum(guessed), "companies": len(have), "weight": sum(row["weight"] for row in have) * 100,
                          "estimated": sum(map(abs, guessed)) / size * 100 if size else 0,
                          "growth": (now / then - 1) * 100 if then > 0 and now > 0 else None,
                          "margin": part / whole * 100 if whole > 0 and key != base else None}
        key, _, top, bottom = RETURN_ON_EQUITY
        a, b = pair(period, top, period, bottom)
        if b > 0:
            cells[key] = {"value": a / b * 100}
        periods[period] = cells
    ratios = {}
    for name, key in MULTIPLES + YIELDS:
        have = [row for row in rows if key in row["periods"]["ttm"]]
        price = sum(row["weight"] if basis == "share" else row["whole"] * row["cap"] for row in have)
        earned = sum(row[basis] * row["periods"]["ttm"][key] for row in have)
        if (name, key) in YIELDS:
            ratios[name] = earned / price * 100 if price else None
        else:
            ratios[name] = price / earned if earned > 0 else None
    parts = [ratios["dividendYield"], ratios["buybackYield"]]
    ratios["shareholderYield"] = None if None in parts else sum(parts)
    return {"periods": periods, "ratios": ratios}
