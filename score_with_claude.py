#!/usr/bin/env python3
"""Fill in an "AI Subagents" run with bare Claude sessions on the user's Claude plan.

Each stock gets its own `claude -p` session holding only the run's prompt: no tools, skills, CLAUDE.md
or chat history. That is about 3,000 tokens a stock instead of about 58,000 for a Claude Code subagent,
and nothing said in a chat can sway a score. Needs a one-time `claude /login` in a terminal.

    ./score_with_claude.py RUN_ID --limit 10
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

SYSTEM_PROMPT = "Answer the user's request directly."
SCORE = re.compile(r"score\W{0,6}(\d{1,3}(?:\.\d+)?)", re.I)
# Problems every other stock would hit too, so the script stops instead of trying them all.
FATAL = re.compile(r"not logged in|/login|authenticat|usage limit|limit reached|hit your|rate.?limit|credit", re.I)


class Fatal(Exception):
    pass


def find_claude():
    """The newest claude the desktop app keeps (the one on PATH can be old), else the one on PATH."""
    root = Path.home() / "Library/Application Support/Claude/claude-code"
    found = [path for path in root.glob("*/**/claude.app/Contents/MacOS/claude") if path.is_file()]
    if found:
        version = lambda path: [int(n) for n in re.findall(r"\d+", path.relative_to(root).parts[0])]
        return str(max(found, key=version))
    return shutil.which("claude")


def clean_env():
    """Only the basics. The shell profile points claude at OpenRouter through ANTHROPIC_* variables,
    and a run must use the Claude sign-in and the model asked for."""
    keep = {key: os.environ[key] for key in ("HOME", "USER", "TMPDIR") if key in os.environ}
    return {**keep, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}


def call(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data, {"Content-Type": "application/json"})
    for attempt in range(10):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            raise RuntimeError(error.read().decode(errors="replace")[:300]) from error
        except OSError:  # the app is restarting: wait for it rather than lose a finished score
            if attempt == 9:
                raise
            time.sleep(2)


def ask(claude, model, effort, prompt, timeout):
    """The reply of one bare session, as claude reports it. Raises Fatal for problems every other
    prompt would hit too."""
    command = [claude, "-p", "--model", model, "--effort", effort, "--safe-mode", "--tools", "",
               "--system-prompt", SYSTEM_PROMPT, "--no-session-persistence", "--output-format", "json"]
    with tempfile.TemporaryDirectory() as folder:
        done = subprocess.run(command, input=prompt, capture_output=True, text=True, env=clean_env(),
                              cwd=folder, timeout=timeout)
    try:
        reply = json.loads(done.stdout)
    except ValueError:
        reply = {"is_error": True, "result": done.stderr or done.stdout or f"exit code {done.returncode}"}
    text = str(reply.get("result") or "").strip()
    if reply.get("is_error") or done.returncode:
        raise (Fatal if FATAL.search(text) else RuntimeError)(text[:300] or "no answer")
    used = list(reply.get("modelUsage") or {})
    if used != [model]:
        raise Fatal(f"asked for {model} but the answer came from {', '.join(used) or 'an unknown model'}")
    return {**reply, "result": text}


def score(claude, model, effort, prompt, timeout):
    reply = ask(claude, model, effort, prompt, timeout)
    text = reply["result"]
    scores = [float(value) for value in SCORE.findall(text)]
    if not scores or scores[-1] > 100:
        raise RuntimeError("no score in the answer")
    usage = reply["usage"]
    tokens_in = sum(usage.get(key) or 0 for key in
                    ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    tokens_out = usage.get("output_tokens") or 0
    result = {"score": scores[-1], "rawResponse": text, "durationMs": reply["duration_ms"],
              "inputTokens": tokens_in, "outputTokens": tokens_out, "totalTokens": tokens_in + tokens_out}
    return result, reply.get("total_cost_usd") or 0


def main():
    parser = argparse.ArgumentParser(description="Fill in an AI Subagents run with bare Claude sessions.")
    parser.add_argument("run_id", type=int)
    parser.add_argument("--model", default="claude-opus-5-6", help="full model id (default %(default)s)")
    parser.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    parser.add_argument("--limit", type=int, help="score at most this many of the waiting stocks")
    parser.add_argument("--workers", type=int, default=4, help="stocks at a time (default %(default)s)")
    parser.add_argument("--timeout", type=int, default=600, help="seconds allowed per stock")
    parser.add_argument("--server", default="http://localhost:3001")
    parser.add_argument("--claude", help="path to the claude command (default: the newest found)")
    args = parser.parse_args()

    claude = args.claude or find_claude()
    if not claude:
        sys.exit("The claude command was not found.")
    waiting = call(f"{args.server}/api/runs/{args.run_id}/pending")["pending"][:args.limit]
    if not waiting:
        sys.exit("Nothing is waiting in this run.")
    print(f"Scoring {len(waiting)} stocks with {args.model} at {args.effort} effort")
    stop = threading.Event()

    def work(stock):
        if stop.is_set():
            return None
        try:
            result, cost = score(claude, args.model, args.effort, stock["renderedPrompt"], args.timeout)
        except Fatal:
            stop.set()
            raise
        call(f"{args.server}/api/runs/{args.run_id}/results",
             {"model": f"{args.model}-{args.effort}", "results": [{"ticker": stock["ticker"], **result}]})
        return result, cost

    saved, total, problem = 0, 0.0, None
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        jobs = {pool.submit(work, stock): stock["ticker"] for stock in waiting}
        for job in as_completed(jobs):
            try:
                outcome = job.result()
            except Fatal as error:
                problem = str(error)
            except Exception as error:  # left waiting, so running the script again retries it
                print(f"{jobs[job]}: not scored ({error})", flush=True)
            else:
                if outcome:
                    result, cost = outcome
                    saved, total = saved + 1, total + cost
                    print(f"{jobs[job]}: {result['score']:g}  ({result['totalTokens']:,} tokens)", flush=True)
    print(f"Saved {saved} of {len(waiting)}. Would be ${total:.2f} at API prices; it used the Claude plan instead.")
    if problem:
        sys.exit(f"Stopped early: {problem}\nUnscored stocks are still waiting; run this again to carry on.")
    if saved < len(waiting):
        sys.exit(1)


if __name__ == "__main__":
    main()
