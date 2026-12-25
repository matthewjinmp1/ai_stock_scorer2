#!/usr/bin/env python3
"""Short company descriptions from a free OpenRouter model, or from Claude.

Asks Meta's Muse Ember 1.1 (the free variant on OpenRouter, $0 per token) what each of
the top 2,000 US companies does, in 50 words or fewer. Each request covers 20 companies
and requests go out a few seconds apart, well under the free tier's 20 a minute
(about 100 requests, roughly 10 minutes for all 2,000).

Only companies without a saved description are asked. A stopped run picks up where it
left off, and later runs only cover companies that are new to the top 2,000. --redo
asks again for every company. The server runs it about once a day when any are missing.

    ./fetch_descriptions_to_db.py --claude [--limit N]

writes the top 2,000 companies of any country with Claude Opus 5.6 instead, biggest first, replacing
other models' text. It uses bare Claude sessions on the Claude plan, 20 companies each. --limit stops
after that many, and running it again carries on with the ones Claude has not written yet.
"""
import argparse
import fcntl
import http.client
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "meta/muse-ember-1.1:free"
MAX_WORDS = 50
TOP_US = 2000
BATCH = 20
PROMPT = """Describe what each company below does, in plain English, in at most 50 words each.
Say what it sells or provides and to whom, and name its main products, brands or segments
where that helps. One or two factual sentences, current as of your knowledge.
No hype and no opinions about the stock.

Reply with only a JSON object that maps each ticker, exactly as given, to its description.

{companies}"""

CLAUDE_MODEL = "claude-opus-5-6"
CLAUDE_PROMPT = """Describe what each company below does, in plain English, in about 35 words and never more than 45.
Say what it sells or provides and to whom, how it mainly makes money, and name its main products,
brands or segments where that helps. One or two complete, factual sentences, starting with the
company's name. No hype, no opinions about the stock, no share prices, rankings or dates.

Each line gives the ticker, name, country and rough industry tags (the tags can be loose). Use only
what you know: if you are not sure which company it is or what it does, map its ticker to null
rather than guess.

Reply with only a JSON object that maps each ticker, exactly as given, to its description.

{companies}"""


def load_key():
    if os.environ.get("OPENROUTER_KEY"):
        return os.environ["OPENROUTER_KEY"]
    env_path = ROOT / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            key, _, value = line.strip().partition("=")
            if key.strip() == "OPENROUTER_KEY":
                return value.strip().strip('"').strip("'")
    raise SystemExit("OPENROUTER_KEY is not set")


def create_schema(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS company_descriptions (
            ticker TEXT PRIMARY KEY, description TEXT NOT NULL,
            model TEXT NOT NULL, created_at INTEGER NOT NULL)"""
    )


def top_us_companies(connection, limit=TOP_US):
    """The largest US-listed companies by market cap (dot tickers are foreign listings)."""
    return connection.execute(
        """SELECT ticker, name FROM companies
           WHERE country IN ('USA', 'United States') AND INSTR(ticker, '.') = 0
           ORDER BY rank LIMIT ?""",
        (limit,),
    ).fetchall()


def missing_companies(connection, limit=TOP_US):
    create_schema(connection)
    have = {row[0] for row in connection.execute("SELECT ticker FROM company_descriptions")}
    return [(ticker, name) for ticker, name in top_us_companies(connection, limit) if ticker not in have]


def trim_words(text, limit=MAX_WORDS):
    """Collapse whitespace and keep at most `limit` words, ending at a full sentence when one fits."""
    words = " ".join(str(text).split()).split(" ")
    if len(words) <= limit:
        return " ".join(words)
    cut = " ".join(words[:limit])
    end = max(cut.rfind(". "), cut.rfind("; "))
    if cut.endswith("."):
        return cut
    if end >= len(cut) // 2:
        return cut[: end + 1]
    return cut.rstrip(",;:") + "…"


def parse_descriptions(content, tickers):
    """The model's JSON object -> {ticker: description} for the tickers that were asked."""
    match = re.search(r"\{.*\}", content or "", re.S)
    if not match:
        return {}
    try:
        data = json.loads(match.group(0), strict=False)  # tolerate raw line breaks inside strings
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    wanted = {ticker.upper(): ticker for ticker in tickers}
    out = {}
    for key, value in data.items():
        ticker = wanted.get(str(key).strip().upper())
        if ticker and isinstance(value, str) and value.strip():
            out[ticker] = trim_words(value)
    return out


def ask(batch, key, attempts=4):
    return ask_prompt(PROMPT.format(companies="\n".join(f"{ticker}: {name}" for ticker, name in batch)), key, attempts)


spent = {"usd": 0.0}  # what the requests of this process cost, as OpenRouter reports it


class DailyLimit(RuntimeError):
    """OpenRouter's daily allowance of free-model requests is used up (it resets at midnight UTC)."""


def ask_prompt(prompt, key, attempts=4, model=MODEL, **options):
    """The model's reply to a prompt, waiting out rate limits and retrying dropped connections."""
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": 16000,
        **options,
    }).encode()
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://localhost",
        "X-Title": "AI Stock Scorer",
    }
    for attempt in range(1, attempts + 1):
        try:
            request = urllib.request.Request(API_URL, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(request, timeout=300) as response:
                payload = json.load(response)
            if payload.get("error"):
                raise RuntimeError(payload["error"].get("message") or str(payload["error"]))
            spent["usd"] += float((payload.get("usage") or {}).get("cost") or 0)
            return payload["choices"][0]["message"].get("content") or ""
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and b"per-day" in exc.read():
                raise DailyLimit("OpenRouter's free requests for today are used up") from exc
            if exc.code in (401, 402, 403, 404) or attempt == attempts:
                raise
            # 429: the free tier's per-minute limit; wait it out.
            time.sleep(60 if exc.code == 429 else 15 * attempt)
        # Dropped connections (reset, timeout, cut-off reply) and bad replies are retried.
        except DailyLimit:
            raise
        except (OSError, http.client.HTTPException, RuntimeError, KeyError, IndexError, json.JSONDecodeError):
            if attempt == attempts:
                raise
            time.sleep(15 * attempt)
    return ""


def save(connection, descriptions, model=MODEL):
    now = int(time.time())
    with connection:
        connection.executemany(
            """INSERT INTO company_descriptions (ticker, description, model, created_at) VALUES (?, ?, ?, ?)
               ON CONFLICT(ticker) DO UPDATE SET description = excluded.description,
                   model = excluded.model, created_at = excluded.created_at""",
            [(ticker, text, model, now) for ticker, text in descriptions.items()],
        )


def run(db_path, limit=TOP_US, batch_size=BATCH, pause=4.0, redo=False, passes=2, log=print):
    key = load_key()
    with sqlite3.connect(db_path, timeout=30) as connection:
        create_schema(connection)
        todo = top_us_companies(connection, limit) if redo else missing_companies(connection, limit)
        saved, requests = 0, 0
        for number in range(1, passes + 1):
            if not todo:
                break
            log(f"Pass {number}: {len(todo):,} companies, {batch_size} per request", flush=True)
            for start in range(0, len(todo), batch_size):
                batch = todo[start:start + batch_size]
                if requests:
                    time.sleep(pause)
                requests += 1
                started = time.time()
                got = parse_descriptions(ask(batch, key), [ticker for ticker, _ in batch])
                save(connection, got)
                saved += len(got)
                log(f"  {start + len(batch):,}/{len(todo):,}: saved {len(got)} of {len(batch)} in {time.time() - started:.0f}s", flush=True)
            todo = missing_companies(connection, limit)
        total = connection.execute("SELECT COUNT(*) FROM company_descriptions").fetchone()[0]
    log(f"Saved {saved:,} descriptions in {requests} requests; {total:,} stored; {len(todo)} still missing")
    return len(todo)


def claude_todo(connection, model_label, redo=False):
    """[(ticker, name, country, industry)]: the top companies of any country without a description by
    this model, biggest first."""
    from server import industries_for_tickers, scoring_companies  # leaves out delisted and foreign double listings

    create_schema(connection)
    done = set() if redo else {row[0] for row in connection.execute(
        "SELECT ticker FROM company_descriptions WHERE model = ?", (model_label,))}
    companies = [company for company in scoring_companies(TOP_US) if company["ticker"] not in done]
    industries = industries_for_tickers(connection, [company["ticker"] for company in companies])
    return [(company["ticker"], company["name"], company["country"], industries.get(company["ticker"], ""))
            for company in companies]


def run_with_claude(db_path, limit=None, redo=False, effort="high", batch_size=BATCH, workers=5, log=print):
    """Fill in descriptions with bare Claude sessions. Returns how many of the asked ones were not saved."""
    import score_with_claude

    claude = score_with_claude.find_claude()
    if not claude:
        raise SystemExit("The claude command was not found.")
    label = f"{CLAUDE_MODEL}-{effort}"
    failed = []  # set once a problem would stop every other session too

    def write(batch):
        if failed:
            return batch, "", 0, 0, "stopped"
        lines = "\n".join(f"{ticker}: {name} ({country}{'; ' + industry if industry else ''})"
                          for ticker, name, country, industry in batch)
        try:
            reply = score_with_claude.ask(claude, CLAUDE_MODEL, effort, CLAUDE_PROMPT.format(companies=lines), 600)
        except score_with_claude.Fatal as exc:
            failed.append(str(exc))
            return batch, "", 0, 0, str(exc)
        except Exception as exc:
            return batch, "", 0, 0, str(exc)
        return batch, reply["result"], reply.get("total_cost_usd") or 0, reply["usage"].get("output_tokens") or 0, None

    connection = sqlite3.connect(db_path, timeout=30)
    todo = claude_todo(connection, label, redo)[:limit]
    log(f"{len(todo):,} companies, {batch_size} per session, {CLAUDE_MODEL} at {effort} effort", flush=True)
    saved, cost, tokens, skipped = 0, 0.0, 0, []
    batches = [todo[start:start + batch_size] for start in range(0, len(todo), batch_size)]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for batch, text, spent_usd, output, error in pool.map(write, batches):
            got = parse_descriptions(text, [company[0] for company in batch])
            save(connection, got, label)
            saved, cost, tokens = saved + len(got), cost + spent_usd, tokens + output
            skipped += [company[0] for company in batch if company[0] not in got]
            if error:
                log(f"  {error}", flush=True)
    connection.close()
    log(f"Saved {saved:,} of {len(todo):,}; {tokens:,} output tokens. Would be ${cost:.2f} at API prices; "
        "it used the Claude plan instead.")
    if skipped:
        log(f"Not saved: {', '.join(skipped)}")
    if failed:
        log(f"Stopped early: {failed[0]}\nRun this again to carry on.")
    return len(skipped)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=str(ROOT / "companies.db"))
    parser.add_argument("--limit", type=int, help="How many of the largest US companies (with --claude: how many to write now).")
    parser.add_argument("--claude", action="store_true", help="Top companies of any country, by Claude Opus 5.6 on the Claude plan.")
    parser.add_argument("--effort", default="high", choices=["low", "medium", "high"], help="With --claude (default %(default)s).")
    parser.add_argument("--batch", type=int, default=BATCH, help="Companies per request.")
    parser.add_argument("--pause", type=float, default=4.0, help="Seconds between requests.")
    parser.add_argument("--redo", action="store_true", help="Ask again for companies that already have one.")
    args = parser.parse_args()
    # One run at a time (the server's daily fill and a manual run would ask twice).
    lock = open(ROOT / "description_refresh.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("Another description run is in progress; leaving it to finish.")
        return
    started = time.time()
    limit = args.limit or TOP_US
    if args.claude:
        still_missing = run_with_claude(args.db, args.limit, args.redo, args.effort, args.batch)
    else:
        still_missing = run(args.db, limit, args.batch, args.pause, args.redo)
    print(f"Done in {time.time() - started:.0f}s")
    sys.exit(1 if still_missing > limit // 10 else 0)


if __name__ == "__main__":
    main()
