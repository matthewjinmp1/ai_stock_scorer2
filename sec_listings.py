"""Which tickers trade on a US stock exchange today, from the SEC's ticker file
(https://www.sec.gov/files/company_tickers_exchange.json: every SEC filer's tickers with
their exchange: NYSE, Nasdaq, CBOE, TXSE or OTC).

CompaniesMarketCap keeps companies after they are bought out or merged (at a frozen price),
and the daily refresh only reaches its top 2,000, so it cannot tell when a US stock has
stopped trading. The SEC file can: a delisted company's ticker drops out of it.

One request a day at most (the SEC asks for a contact in the User-Agent: SEC_CONTACT in
.env), cached in data/sec_listings.json. Until a full file has been saved, nothing is
treated as unlisted, so a failed download never hides stocks."""
import json
import os
import threading
import time
import urllib.request
from pathlib import Path

URL = "https://www.sec.gov/files/company_tickers_exchange.json"
CACHE_PATH = Path(__file__).resolve().parent / "data" / "sec_listings.json"
REFRESH_SECONDS = 24 * 3600
RETRY_SECONDS = 3600
MIN_TICKERS = 5000  # a short or broken file is ignored

_lock = threading.Lock()
_state = {"mtime": None, "exchanges": None, "last_attempt": 0.0, "error": None}


def normalize(ticker):
    # CompaniesMarketCap writes share classes with a dash (BRK-B); so does the SEC, mostly.
    return str(ticker or "").strip().upper().replace(".", "-")


def save(payload, fetched_at=None):
    """Store the SEC file (its {"fields", "data"} JSON) as {ticker: exchange}."""
    fields = payload.get("fields") or []
    index = {name: position for position, name in enumerate(fields)}
    exchanges = {}
    for row in payload.get("data") or []:
        ticker = normalize(row[index["ticker"]])
        exchange = row[index["exchange"]] or ""
        # A company can file several tickers; keep the exchange-listed one if any.
        if ticker and (ticker not in exchanges or not listed_exchange(exchanges[ticker])):
            exchanges[ticker] = exchange
    if len(exchanges) < MIN_TICKERS:
        raise ValueError(f"SEC ticker file has only {len(exchanges)} tickers")
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = CACHE_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps({"fetched_at": fetched_at or time.time(), "exchanges": exchanges}))
    temporary.replace(CACHE_PATH)


def _load():
    try:
        mtime = CACHE_PATH.stat().st_mtime
    except OSError:
        return None
    if _state["mtime"] != mtime:
        try:
            data = json.loads(CACHE_PATH.read_text())
            exchanges = data.get("exchanges") or {}
            _state.update(mtime=mtime, exchanges=exchanges if len(exchanges) >= MIN_TICKERS else None,
                          fetched_at=data.get("fetched_at"))
        except (OSError, ValueError):
            _state.update(mtime=mtime, exchanges=None)
    return _state["exchanges"]


def fetched_at():
    with _lock:
        _load()
        return _state.get("fetched_at")


def refresh_if_due():
    """Download the SEC file when the saved one is a day old (or missing). Quiet on failure;
    the old file keeps working and the next try waits an hour."""
    with _lock:
        _load()
        age = time.time() - (_state.get("fetched_at") or 0)
        if age < REFRESH_SECONDS or time.time() - _state["last_attempt"] < RETRY_SECONDS:
            return False
        _state["last_attempt"] = time.time()
    contact = os.environ.get("SEC_CONTACT")
    if not contact:
        _state["error"] = "SEC_CONTACT is not set in .env"
        return False
    try:
        request = urllib.request.Request(URL, headers={
            "User-Agent": f"ai-stock-scorer personal research app {contact}",
            "Accept-Encoding": "identity",
        })
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = json.load(response)
        with _lock:
            save(payload)
            _state["error"] = None
        return True
    except Exception as exc:  # network, SEC outage, bad file: keep the saved one
        _state["error"] = str(exc)
        return False


def listed_exchange(exchange):
    return bool(exchange) and exchange.upper() != "OTC"


def unlisted_reason(ticker):
    """Why a US stock does not count as exchange-listed today, or None if it does (or if no
    SEC file has been saved yet)."""
    with _lock:
        exchanges = _load()
    if not exchanges:
        return None
    exchange = exchanges.get(normalize(ticker))
    if exchange is None:
        return "not on the SEC's list of current tickers (delisted, merged, bought out or not SEC-registered)"
    if not listed_exchange(exchange):
        return "traded over the counter, not on a stock exchange"
    return None
