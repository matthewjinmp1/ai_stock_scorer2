#!/usr/bin/env python3
"""Shorten a run's conclusions to 50 words or fewer.

    ./shorten_conclusions.py RUN_ID --claude [--limit N] [--redo]

Only the conclusion shown in the run's table changes. The full response, with its original
conclusion, and the score are left alone. --claude uses bare Claude sessions on the Claude plan, 20
conclusions each and five at a time; without it, a free OpenRouter model does 10 per request, a few
seconds apart. A stopped run picks up where it left off, and a stock that is scored again later goes
back to its full conclusion until this is run again.
"""
import argparse
import hashlib
import json
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import score_with_claude
from fetch_descriptions_to_db import DailyLimit, ask_prompt, load_key, spent

ROOT = Path(__file__).resolve().parent
MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
MAX_WORDS = 50
BATCH = 10
PROMPT = """Rewrite each stock conclusion below as three short, complete sentences of about 13 words each, 40 words
in total. Sentence 1 starts with the company's name and gives its main strengths, sentence 2 the main
risks, and sentence 3 the verdict: how the original weights the stock (underweight, market weight,
overweight, and how strongly).

Write plain, natural English with verbs, not lists of keywords. Pick only the two most important
reasons on each side and leave the rest out. Use only what the original says: add no facts,
numbers or opinions of your own. No headings, no bold, no score, and don't mention that it is a
conclusion or a summary.

Reply with only a JSON object that maps each ticker, exactly as given, to its shortened text.

{conclusions}"""
TRIM_PROMPT = """Each stock conclusion below is too long. Cut it to at most 40 words by dropping the least important
reasons. Keep complete sentences and the verdict (how it weights the stock), and add nothing.

Reply with only a JSON object that maps each ticker, exactly as given, to its shortened text.

{conclusions}"""


def create_schema(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS short_conclusions (
            run_id INTEGER NOT NULL, ticker TEXT NOT NULL, conclusion TEXT NOT NULL,
            source_hash TEXT NOT NULL, model TEXT NOT NULL, created_at INTEGER NOT NULL,
            PRIMARY KEY (run_id, ticker))"""
    )


def source_hash(conclusion):
    """Ties a short text to the conclusion it was made from, so a new answer never shows an old one."""
    return hashlib.sha1(conclusion.encode("utf-8")).hexdigest()


def word_count(text):
    return len(text.split())


def short_conclusions(connection, run_id, tickers=None):
    """{ticker: (source hash, short text)} saved for a run."""
    try:
        rows = connection.execute(
            "SELECT ticker, source_hash, conclusion FROM short_conclusions WHERE run_id = ?", (run_id,)
        ).fetchall()
    except sqlite3.OperationalError:
        return {}  # nothing has been shortened yet
    wanted = None if tickers is None else set(tickers)
    return {row[0]: (row[1], row[2]) for row in rows if wanted is None or row[0] in wanted}


def pending(connection, run_id, redo=False):
    """[(ticker, company, conclusion)] still over the limit without a current short version."""
    from server import response_conclusion  # server.py imports this module

    done = {} if redo else short_conclusions(connection, run_id)
    todo = []
    for ticker, name, raw in connection.execute(
        "SELECT ticker, company_name, raw_response FROM scoring_results "
        "WHERE run_id = ? AND score IS NOT NULL AND error IS NULL ORDER BY market_cap_value DESC", (run_id,)
    ):
        conclusion = response_conclusion(raw)
        if not conclusion or word_count(conclusion) <= MAX_WORDS:
            continue
        if done.get(ticker, (None,))[0] != source_hash(conclusion):
            todo.append((ticker, name, conclusion))
    return todo


def problem(short, original):
    """Why a shortened text can't be used, or None."""
    if word_count(short) > MAX_WORDS:
        return "too long"
    if word_count(short) < 15 or not re.search(r"[.!?][\"')\]]*$", short):
        return "cut off"
    if re.search("weight", original, re.I) and not re.search("weight", short, re.I):
        return "no verdict"
    numbers = lambda text: set(re.findall(r"\d+(?:\.\d+)?", text.replace(",", "")))
    if numbers(short) - numbers(original):
        return "has a number the original lacks"
    return None


def parse_reply(content, batch):
    """{ticker: text} for the asked tickers that came back usable, {ticker: problem} for the rest, and
    {ticker: text} for the ones that are fine except for being too long."""
    match = re.search(r"\{.*\}", content or "", re.S)
    try:
        data = json.loads(match.group(0), strict=False) if match else {}
    except json.JSONDecodeError:
        data = {}
    given = {str(key).strip().upper(): value for key, value in data.items()} if isinstance(data, dict) else {}
    good, bad, drafts = {}, {}, {}
    for ticker, _name, original in batch:
        value = given.get(ticker.upper())
        text = " ".join(value.replace("**", "").split()) if isinstance(value, str) else ""
        reason = problem(text, original) if text else "missing"
        if reason:
            bad[ticker] = reason
            if reason == "too long" and word_count(text) < word_count(original):
                drafts[ticker] = text
        else:
            good[ticker] = text
    return good, bad, drafts


def save(connection, run_id, batch, texts, model):
    originals = {ticker: conclusion for ticker, _name, conclusion in batch}
    with connection:
        connection.executemany(
            "INSERT OR REPLACE INTO short_conclusions (run_id, ticker, conclusion, source_hash, model, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [(run_id, ticker, text, source_hash(originals[ticker]), model, int(time.time()))
             for ticker, text in texts.items()],
        )


def run(db_path, run_id, limit=None, batch_size=BATCH, pause=4.0, redo=False, passes=4, model=MODEL, log=print):
    key = load_key()
    connection = sqlite3.connect(db_path, timeout=30)
    create_schema(connection)
    todo = pending(connection, run_id, redo)[:limit]
    requests = 0
    drafts = {}  # too-long attempts, trimmed on the next pass rather than started over
    for number in range(1, passes + 1):
        if not todo:
            break
        log(f"Pass {number}: {len(todo):,} conclusions, {batch_size} per request", flush=True)
        left = []
        for start in range(0, len(todo), batch_size):
            batch = todo[start:start + batch_size]
            if requests:
                time.sleep(pause)
            requests += 1
            started = time.time()
            trimming = all(ticker in drafts for ticker, _name, _conclusion in batch)
            blocks = "\n\n".join(
                f"### {ticker} ({name})\n{drafts[ticker] if trimming else conclusion}" for ticker, name, conclusion in batch)
            prompt = (TRIM_PROMPT if trimming else PROMPT).format(conclusions=blocks)
            try:
                reply = ask_prompt(prompt, key, model=model, reasoning={"enabled": False})
            except DailyLimit as exc:
                log(f"Stopped: {exc}. Run this again after midnight UTC; it carries on from here.")
                connection.close()
                return len(todo) - start + len(left)
            good, bad, long = parse_reply(reply, batch)
            save(connection, run_id, batch, good, model)
            drafts.update(long)
            left.extend(item for item in batch if item[0] in bad)
            log(f"  {start + len(batch):,}/{len(todo):,}: saved {len(good)} of {len(batch)} in {time.time() - started:.0f}s"
                + (f"; again: {', '.join(f'{t} ({why})' for t, why in bad.items())}" if bad else ""), flush=True)
        todo = sorted(left, key=lambda item: item[0] not in drafts)  # drafts together, to trim
    log(f"{requests} requests, ${spent['usd']:.3f}; {len(todo)} left at full length" + (f": {', '.join(t for t, _n, _c in todo)}" if todo else ""))
    connection.close()
    return len(todo)


def run_with_claude(db_path, run_id, limit=None, redo=False, passes=2, model="claude-opus-5-6", effort="high",
                    batch_size=20, workers=5, log=print):
    """Like run(), with bare Claude sessions. Returns how many are left at full length."""
    claude = score_with_claude.find_claude()
    if not claude:
        raise SystemExit("The claude command was not found.")
    connection = sqlite3.connect(db_path, timeout=30)
    create_schema(connection)
    todo = pending(connection, run_id, redo)[:limit]
    failed = []  # set once a problem would stop every other session too

    def shorten(batch):
        if failed:
            return batch, "", 0, "stopped"
        blocks = "\n\n".join(f"### {ticker} ({name})\n{conclusion}" for ticker, name, conclusion in batch)
        try:
            reply = score_with_claude.ask(claude, model, effort, PROMPT.format(conclusions=blocks), 600)
        except score_with_claude.Fatal as exc:
            failed.append(str(exc))
            return batch, "", 0, str(exc)
        except Exception as exc:
            return batch, "", 0, str(exc)
        return batch, reply["result"], reply.get("total_cost_usd") or 0, None

    cost = 0.0
    for number in range(1, passes + 1):
        if not todo or failed:
            break
        log(f"Pass {number}: {len(todo):,} conclusions, {batch_size} per session", flush=True)
        left = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            batches = [todo[start:start + batch_size] for start in range(0, len(todo), batch_size)]
            for batch, text, spent_usd, error in pool.map(shorten, batches):
                good, bad, _long = parse_reply(text, batch)
                save(connection, run_id, batch, good, f"{model}-{effort}")
                cost += spent_usd
                left.extend(item for item in batch if item[0] in bad)
                log(f"  saved {len(good)} of {len(batch)}" + (f": {error}" if error else ""), flush=True)
        todo = left
    log(f"{len(todo)} left at full length. Would be ${cost:.2f} at API prices; it used the Claude plan instead.")
    if failed:
        log(f"Stopped early: {failed[0]}\nRun this again to carry on.")
    connection.close()
    return len(todo)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_id", type=int)
    parser.add_argument("--db", default=str(ROOT / "companies.db"))
    parser.add_argument("--limit", type=int, help="Only this many conclusions, biggest companies first.")
    parser.add_argument("--batch", type=int, default=BATCH, help="Conclusions per request.")
    parser.add_argument("--pause", type=float, default=4.0, help="Seconds between requests.")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--claude", action="store_true", help="Use Claude Opus 5.6 on the Claude plan.")
    parser.add_argument("--redo", action="store_true", help="Shorten again even where a short version exists.")
    args = parser.parse_args()
    started = time.time()
    if args.claude:
        run_with_claude(args.db, args.run_id, args.limit, args.redo)
    else:
        run(args.db, args.run_id, args.limit, args.batch, args.pause, args.redo, model=args.model)
    print(f"Done in {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
