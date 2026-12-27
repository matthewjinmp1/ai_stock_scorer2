"""Superinvestor funds scored with a run: each fund's holdings (saved by fetch_funds_to_db.py)
matched to the run's scores, then averaged by how much of the fund each stock is. Stock indexes
(saved by fetch_indexes_to_db.py) are scored the same way; their codes start with "^".

fund_returns.json holds each fund's published yearly returns, collected by hand with their sources."""
import json
from pathlib import Path

import fetch_betas_to_db
import fetch_indexes_to_db
from fetch_funds_to_db import BASE_URL, BLARKAD_URL, EXTRA_FUNDS, create_schema

RETURNS_PATH = Path(__file__).with_name("fund_returns.json")

# Share classes of one company. A run scores one class, so a fund holding the other still counts.
SHARE_CLASSES = [
    ("GOOGL", "GOOG"), ("BRK-A", "BRK-B"), ("FOXA", "FOX"), ("NWSA", "NWS"), ("LBRDA", "LBRDK"),
    ("LBTYA", "LBTYB", "LBTYK"), ("LILA", "LILAK"), ("FWONA", "FWONK"), ("LLYVA", "LLYVK"),
    ("BATRA", "BATRK"), ("Z", "ZG"), ("UA", "UAA"), ("HEI", "HEI-A"), ("LEN", "LEN-B"),
    ("BF-A", "BF-B"), ("MOG-A", "MOG-B"), ("UHAL", "UHAL-B"), ("BIO", "BIO-B"), ("CWEN", "CWEN-A"),
    ("GEF", "GEF-B"), ("RUSHA", "RUSHB"), ("CRD-A", "CRD-B"), ("HUB-A", "HUB-B"), ("MKC", "MKC-V"),
    ("LGF-A", "LGF-B"), ("CENT", "CENTA"), ("GTN", "GTN-A"), ("WSO", "WSO-B"), ("PSKY", "PARA", "PARAA"),
]
_CLASS_OF = {ticker: group for group in SHARE_CLASSES for ticker in group}


def run_ticker(ticker, known):
    """The ticker `known` lists this stock under (BRK.B is BRK-B there, GOOGL may be GOOG), or None."""
    ticker = str(ticker or "").upper().replace(".", "-").replace("/", "-")
    for candidate in (ticker, *_CLASS_OF.get(ticker, ())):
        if candidate in known:
            return candidate
    return None


def scored_runs(connection):
    """Runs a fund can be scored with, newest first."""
    rows = connection.execute(
        """
        SELECT runs.id, runs.name, runs.model, COUNT(*) AS scored
        FROM scoring_runs AS runs JOIN scoring_results AS results ON results.run_id = runs.id
        WHERE runs.deleted_at IS NULL AND runs.run_type = 'scoring'
          AND results.score IS NOT NULL AND results.error IS NULL
        GROUP BY runs.id ORDER BY runs.id DESC
        """
    ).fetchall()
    return [dict(row) for row in rows]


def default_run_id(runs):
    """The newest run that scored at least half as many stocks as the biggest one: small test
    runs match too few holdings to say anything about a fund."""
    most = max((run["scored"] for run in runs), default=0)
    return next((run["id"] for run in runs if run["scored"] * 2 >= most), None)


def run_scores(connection, run_id):
    rows = connection.execute(
        "SELECT ticker, score, market_cap_value FROM scoring_results "
        "WHERE run_id = ? AND score IS NOT NULL AND error IS NULL", (run_id,)
    ).fetchall()
    return {row["ticker"].upper(): (float(row["score"]), row["market_cap_value"] or 0) for row in rows}


def weighted_average(pairs):
    """Average of (score, weight) pairs, or None when nothing has weight."""
    total = sum(weight for _score, weight in pairs)
    return sum(score * weight for score, weight in pairs) / total if total else None


def score_holdings(holdings, scores):
    """Adds `score` and `run_ticker` to each holding and returns the fund's figures. Averages are
    over the scored stocks only; `scored_share` says how much of the fund that is."""
    total = sum(holding["value"] for holding in holdings)
    scored = []
    for holding in holdings:
        match = run_ticker(holding["ticker"], scores)
        holding["run_ticker"] = match
        holding["score"] = scores[match][0] if match else None
        holding["weight"] = 100 * holding["value"] / total if total else 0
        if match:
            scored.append(holding)
    pairs = [(holding["score"], holding["value"]) for holding in scored]
    scored_value = sum(value for _score, value in pairs)
    best = max(scored, key=lambda holding: (holding["score"], holding["value"]), default=None)
    worst = min(scored, key=lambda holding: (holding["score"], -holding["value"]), default=None)
    brief = lambda holding: {key: holding[key] for key in ("ticker", "name", "score", "weight")} if holding else None
    return {
        "score": weighted_average(pairs),
        "simple_score": sum(score for score, _value in pairs) / len(pairs) if pairs else None,
        "scored_count": len(scored),
        "scored_share": 100 * scored_value / total if total else 0,
        "above_50_share": 100 * sum(v for s, v in pairs if s >= 50) / scored_value if scored_value else None,
        "top": brief(max(holdings, key=lambda holding: holding["value"], default=None)),
        "best": brief(best), "worst": brief(worst),
    }


def stock_betas(connection):
    """{ticker: beta}, as fetch_betas_to_db.py saved them."""
    fetch_betas_to_db.create_schema(connection)
    return {row["ticker"]: row["beta"] for row in connection.execute("SELECT ticker, beta FROM company_betas")}


def holdings_beta(holdings, betas, weight="value"):
    """The stocks' average beta by weight, over the stocks that have one (new listings don't);
    `beta_share` is the percent of the weight that is."""
    total, pairs = 0, []
    for holding in holdings:
        size = float(holding.get(weight) or 0)
        total += size
        match = run_ticker(holding["ticker"], betas)
        if match:
            pairs.append((betas[match], size))
    covered = sum(size for _beta, size in pairs)
    return {"beta": weighted_average(pairs), "beta_share": 100 * covered / total if total else 0}


def market_beta(connection, betas):
    """The S&P 500's beta worked out the same way, to compare with. Not quite 1, because today's
    biggest companies were not always this big."""
    fetch_indexes_to_db.create_schema(connection)
    return holdings_beta(_index_members(connection, "^SP500"), betas)["beta"]


def portfolio_beta(connection, holdings):
    """A built portfolio's beta; each holding has a ticker and a portfolio_weight."""
    if not isinstance(holdings, list) or not all(isinstance(holding, dict) and holding.get("ticker") for holding in holdings):
        raise ValueError("Holdings must be a list of stocks.")
    betas = stock_betas(connection)
    return {**holdings_beta(holdings, betas, "portfolio_weight"), "market_beta": market_beta(connection, betas)}


def _holdings(connection):
    by_fund = {}
    for row in connection.execute(
        "SELECT code, ticker, name, value, activity FROM fund_holdings ORDER BY code, position"
    ):
        by_fund.setdefault(row["code"], []).append(dict(row))
    return by_fund


def fund_histories(connection, scores, code=None):
    """{fund code: [{"quarter", "score", "scored_share"}]}, oldest first: this run's scores applied to
    each fund's 20 biggest holdings (all Dataroma keeps) at the end of every quarter. `scored_share` is
    the percent of the whole portfolio that was scored. With `code`, one fund, each quarter with its stocks."""
    matches, quarters = {}, {}
    query = "SELECT code, quarter, ticker, name, weight FROM fund_history"
    for row in connection.execute(f"{query} WHERE code = ?" if code else query, (code,) if code else ()):
        if row["ticker"] not in matches:
            matches[row["ticker"]] = run_ticker(row["ticker"], scores)
        quarters.setdefault((row["code"], row["quarter"]), []).append((row, matches[row["ticker"]]))
    histories = {}
    for (fund, quarter), stocks in sorted(quarters.items()):
        pairs = [(scores[match][0], row["weight"]) for row, match in stocks if match]
        entry = {"quarter": quarter, "score": weighted_average(pairs), "scored_share": sum(weight for _score, weight in pairs)}
        if code:
            entry["stocks"] = [
                {"ticker": row["ticker"], "name": row["name"], "weight": row["weight"], "score": scores[match][0] if match else None}
                for row, match in sorted(stocks, key=lambda stock: -stock[0]["weight"])
            ]
        histories.setdefault(fund, []).append(entry)
    return histories


def average_history(histories, minimum=50):
    """[[quarter, average score, funds]] over the funds with at least `minimum` percent scored that quarter."""
    by_quarter = {}
    for entries in histories.values():
        for entry in entries:
            if entry["score"] is not None and entry["scored_share"] >= minimum:
                by_quarter.setdefault(entry["quarter"], []).append(entry["score"])
    return [[quarter, sum(found) / len(found), len(found)] for quarter, found in sorted(by_quarter.items())]


def _pick_run(runs, run_id):
    if run_id is not None and any(run["id"] == run_id for run in runs):
        return run_id
    return default_run_id(runs)


def fund_returns():
    """{fund code: {"since_after", "since_before", "ten_after", "ten_before": figure}}, with only the
    figures a fund has published. No file (or a broken one) just leaves the columns empty."""
    try:
        return json.loads(RETURNS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _fund_facts(row):
    if row["code"] in EXTRA_FUNDS:
        return {**dict(row), "source": "Blarkad", "url": f"{BLARKAD_URL}/manager/{EXTRA_FUNDS[row['code']][1]}"}
    return {**dict(row), "source": "Dataroma", "url": f"{BASE_URL}/m/holdings.php?m={row['code']}"}


def _index_facts(row):
    return {**dict(row), "url": f"https://www.ishares.com/us/products/{row['product']}/"}


def _index_members(connection, code):
    return [{**dict(row), "activity": ""} for row in connection.execute(
        "SELECT ticker, name, value FROM index_members WHERE code = ? ORDER BY position", (code,))]


def index_list(connection, scores, betas):
    """The S&P 500, 400 and 600 and the Russell 2000 scored with one run, in that order."""
    fetch_indexes_to_db.create_schema(connection)
    rows = {row["code"]: row for row in connection.execute("SELECT * FROM market_indexes")}
    listed = []
    for code, *_rest in fetch_indexes_to_db.INDEXES:
        if code in rows:
            members = _index_members(connection, code)
            listed.append({**_index_facts(rows[code]), **score_holdings(members, scores), **holdings_beta(members, betas)})
    return listed


def fund_list(connection, run_id=None):
    """Every fund scored with one run, plus what the run itself averages when weighted by market
    cap (roughly what an index fund of the same stocks would score)."""
    create_schema(connection)
    runs = scored_runs(connection)
    run_id = _pick_run(runs, run_id)
    scores = run_scores(connection, run_id) if run_id else {}
    holdings = _holdings(connection)
    betas = stock_betas(connection)
    returns = fund_returns()
    histories = fund_histories(connection, scores)
    funds = []
    for row in connection.execute("SELECT * FROM funds ORDER BY name"):
        funds.append({
            **_fund_facts(row), "returns": returns.get(row["code"], {}),
            # Quarter, score, percent of the portfolio scored: 80 funds times 80 quarters, so kept short.
            "history": [[entry["quarter"], round(entry["score"], 2) if entry["score"] is not None else None,
                         round(entry["scored_share"], 1)] for entry in histories.get(row["code"], [])],
            **score_holdings(holdings.get(row["code"], []), scores),
            **holdings_beta(holdings.get(row["code"], []), betas),
        })
    return {
        "run_id": run_id, "runs": runs, "funds": funds, "indexes": index_list(connection, scores, betas),
        "market_score": weighted_average(list(scores.values())),
        "fetched_at": max((fund["fetched_at"] for fund in funds), default=None),
    }


def fund_detail(connection, code, run_id=None):
    """One fund's (or index's) stocks with the run's scores, biggest first, or None if unknown."""
    create_schema(connection)
    fetch_indexes_to_db.create_schema(connection)
    is_index = code.startswith("^")
    table = "market_indexes" if is_index else "funds"
    row = connection.execute(f"SELECT * FROM {table} WHERE code = ?", (code,)).fetchone()
    if not row:
        return None
    runs = scored_runs(connection)
    run_id = _pick_run(runs, run_id)
    scores = run_scores(connection, run_id) if run_id else {}
    holdings = _index_members(connection, code) if is_index else _holdings(connection).get(code, [])
    betas = stock_betas(connection)
    figures = {**score_holdings(holdings, scores), **holdings_beta(holdings, betas), "market_beta": market_beta(connection, betas)}
    companies = {
        company["ticker"].upper(): company
        for company in connection.execute("SELECT ticker, name, logo FROM companies")
    }
    for holding in holdings:
        match = holding["run_ticker"] or run_ticker(holding["ticker"], companies)
        company = companies.get(match)
        holding["logo"] = company["logo"] if company else ""
        holding["company_ticker"] = match
        if is_index and holding["ticker"] in companies:  # the ETF file has names in capitals
            holding["name"] = companies[holding["ticker"]]["name"]
    history = [] if is_index else fund_histories(connection, scores, code).get(code, [])
    if code in EXTRA_FUNDS:  # and so do the 13F filings
        for stock in [*holdings, *(stock for entry in history for stock in entry["stocks"])]:
            stock["name"] = companies[stock["ticker"]]["name"] if stock["ticker"] in companies else stock["name"].title()
    average = [] if is_index else average_history(fund_histories(connection, scores))
    return {
        "history": history, "average_history": average, "run_id": run_id, "runs": runs, "fund": {**(_index_facts(row) if is_index else _fund_facts(row)), **figures},
        "holdings": holdings, "market_score": weighted_average(list(scores.values())),
    }
