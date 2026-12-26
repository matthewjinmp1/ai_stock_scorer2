"""A portfolio's combined financials, from the shared SEC store in the SEC Financials app
(../sec_financials/bulk.py). Reads that app's saved data only: no web requests.

Two ways to add companies up:
- "share": what the portfolio owns. Each company counts by weight / market cap, so the totals are the
  revenue, profit and so on behind each $1 invested.
- "whole": every company in full, as if they were one big company.

Growth and ratios only compare companies that have both numbers, so a company that listed last
year, or never reports a line, can't distort them."""
import sys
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


def combine(holdings, store=None):
    """holdings: [{"ticker", "portfolio_weight" (percent), "market_cap_value"}]."""
    if not isinstance(holdings, list) or not holdings:
        raise ValueError("No holdings were given.")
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
            "periods": periods_of(summary),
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


def _totals(rows, years, basis):
    def pair(period, first, other_period, second):
        """Both sums over the companies that have both numbers."""
        both = [(row[basis], row["periods"].get(period, {}).get(first), row["periods"].get(other_period, {}).get(second)) for row in rows]
        both = [item for item in both if item[1] is not None and item[2] is not None]
        return sum(f * a for f, a, _ in both), sum(f * b for f, _, b in both)

    margin_of = {key: MARGIN_OF[statement] for statement, items in STATEMENTS.items() for key, _ in items}
    before = {year: str(int(year) - 1) for year in years}
    before["ttm"] = "prior"
    periods = {}
    for period in [*years, "ttm"]:
        cells = {}
        for key, _ in LINES:
            have = [row for row in rows if key in row["periods"].get(period, {})]
            if not have:
                continue
            now, then = pair(period, key, before[period], key)
            part, base = pair(period, key, period, margin_of[key])
            cells[key] = {"value": sum(row[basis] * row["periods"][period][key] for row in have), "companies": len(have),
                          "weight": sum(row["weight"] for row in have) * 100, "growth": (now / then - 1) * 100 if then > 0 and now > 0 else None,
                          "margin": part / base * 100 if base > 0 and key != margin_of[key] else None}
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
