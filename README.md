# ai_stock_scorer2

Scores stocks with AI models (OpenRouter or AI subagents), ranks them, and builds
IBKR order baskets. Runs at http://localhost:3001.

## Pages and layout

- Every page shares one header (tabs plus a Light/Dark toggle that starts from the
  Mac's setting and is remembered). The header, theme and shared helpers live in
  `common.js` and `theme.js`; all styling is in `styles.css` with light and dark tokens.
- The Runs and Starred tabs are sortable, searchable tables (click a header to sort,
  again to flip). Stars toggle right in the table.
- Every table is the same shared one (`data-table.js`): column picker, drag to reorder, resize and
  sorting. A column with `sort: (row) => value` is sortable, and the choice is remembered. The
  scoring queue is the exception: it stays in the order it runs.
- Every table that lists stocks (a run, its queue and Compare tab, Companies, Manual Rankings, a fund's
  or index's holdings, a portfolio and its IBKR export) offers every stock column in its Columns menu:
  rank, score, confidence, market cap, price, industry, country, tokens, cost, conclusion, links and so
  on (`stock-columns.js`). The ones a table did not already have start switched off, and their values are
  read from the local database (`/api/stock-info`) only once one is showing; no website is contacted.
  Long menus have a search box.
  Companies and Manual Rankings belong to no run, so their Run columns use the newest full run.
- Every table's columns can be resized by dragging the right edge of a header
  (double-click the edge to go back to the automatic width). Widths are saved per table
  and synced across devices with the other settings.
- A run's ranking page has a "Latest batch only" toggle (shown once a run has been
  extended) that lists just the stocks the last Extend added, keeping their rank in the
  whole run. Batches are recorded when a run is created or extended; older runs are
  split where scoring paused for over an hour. The choice is remembered.
- A run's **Compare** tab shows how closely it agrees with another run on the stocks both scored:
  score and rank correlation, average scores, the typical gap, a scatter chart, and a table of
  every shared stock with both scores and links to both answers. The picker lists each run with
  its shared-stock count and correlation. The choice is remembered per run.
- The **Funds** page scores about 80 well-known funds with any run you pick: each fund's average
  score weighted by how much of the fund each stock is, next to the same run weighted by market cap
  (about what an index fund would score). Click a fund for its stocks. Stocks a run did not score,
  mostly foreign ones, are left out of the average; "Fund Scored" says how much of the fund that
  leaves, and funds under 50% are hidden unless you change the filter. Share classes of one company
  (GOOGL and GOOG) count as the same stock. A second row of boxes scores the S&P 500, S&P 400,
  S&P 600 and Russell 2000 the same way, each with its simple average and how many members the run
  scored; an index less than half scored is greyed. Click one for its stocks.
- Search (ranking and Companies) matches the start of words in the name, ticker or
  industry, so "ice" finds ICE but not every "Services" company. Commas separate alternatives:
  "msft, amzn" finds both.
- Progress counts leave out hidden stocks (997/997, not 1000/1000). The Extend box counts the same
  way, and extending never adds foreign listings labeled US.
- The SEC Lookup column (Companies and run tables) opens the ticker in the SEC Lookup app
  (port 3010). It and the Stock Dashboard link use the page's own host name, so they work
  over Tailscale too. Opening one makes that app fetch the company from SEC EDGAR if it
  isn't cached.
- "Last scored" takes a number and lists only that many of the most recently scored
  stocks (also remembered; Clear filter resets it).
- The server only serves page files (HTML, CSS, JS, images) from the app folder.
  `.env`, the databases, Python source, logs and `data/` return 404, which matters
  because port 3001 is reachable over Tailscale.

## Export a portfolio to IBKR

In Runs, select **Build Portfolio**, choose the rules, and click **Create portfolio**.
The rules are remembered for next time and shared by every run, except the number of companies,
which always starts at the whole run.
Starting weights can be market cap, the square root of market cap (a middle ground: a company
100 times bigger starts at 10 times the weight), or equal; the score multiplier applies on top.
The portfolio page also shows the average score weighted by each stock's share of the portfolio.
Its Market Cap Distribution tab shows the share of the stocks, and of the weight, in each market cap range.
On the composition page, open **Export to IBKR**, enter a USD budget, and
click **Fetch prices & calculate shares**. Fresh CompaniesMarketCap US prices
are used only for sizing; stored prices are never substituted.

Exports contain BUY / LMT / DAY orders, SMART routing, and fractional quantities
rounded down to four decimal places. Each **LmtPrice** is 5% above the freshly
fetched price, rounded up to the cent, so orders fill like market orders unless
the price rises more than 5% by activation; unfilled orders expire at the close.
**GoodAfterTime** schedules activation at 10:30 Eastern on the next trading day
(strictly after today), skipping weekends and NYSE holidays. **OutsideRth** is
FALSE. The exact date appears before saving. This is a one-time schedule, not a
recurring weekly purchase.

Limit orders are used because IBKR Lite treats market orders placed before the
open as OnOpen orders, which lose commission-free pricing past 10% of monthly
volume; IBKR cancelled such a weekend market basket. Shares are sized so the
total at limit prices fits the budget, which also covers IBKR's cash check.
Commissions are not reserved (IBKR Lite). Review the schedule and
fractional-order acceptance in TWS before transmitting. Unexpected exchange
closures may require reviewing the date manually.

### Read positions and cash with IBKR Flex (works on IBKR Lite)

IBKR Lite blocks the TWS API, so **All cash** and position balancing can read a
Flex Query instead. Flex is reporting-only and cannot place orders.

1. In the IBKR Portal, open **Performance & Reports → Flex Queries** and create an
   **Activity Flex Query** with the **Open Positions** section (Summary; Symbol,
   Asset Class, Currency, Quantity) and the **Cash Report** section. Use XML
   format and period **Last Business Day**. Save it and note its Query ID.
2. On the same page, open **Flex Web Service Configuration**, enable it, and
   generate a token.
3. Add `IBKR_FLEX_TOKEN=...` and `IBKR_FLEX_QUERY_ID=...` to `.env` (not
   committed), then restart the app.

When both are set, the app uses Flex instead of TWS. Flex data is as of the last
business day and excludes pending orders and newer deposits.

**Save IBKR CSV to Jts** replaces `~/Jts/ibkr_basket.csv` only after validation
and a complete write. Saving creates a file; it never submits orders.

Install dependencies with `python3 -m pip install -r requirements.txt`.
Order sizing tests: `node --test test_ibkr_export.mjs`.

## US company confidence run

Requests wait up to 10 seconds for response headers (including the connection
handshake), then track generation time separately. Streaming allows these phases
to be distinguished. A connection timeout tries a different eligible provider of
the same model, up to the configured attempt limit (three by default), without
reusing a timed-out provider. Low-cost mode starts with its selected provider and
may fall back to another provider. If no alternative is available, the stock fails.
The existing generation timeout remains in effect after connection.
Request Details shows separate connection and response durations; the request log
records these for each attempt. This applies to new requests, not workers that
were already running when the application was updated.

Run the saved DeepSeek confidence prompt against every current US company:

```bash
./run_us_confidence_scores.py
```

The command shows the estimated cost and asks for confirmation before sending
requests. It uses 20 concurrent requests by default, saves the run and results
in `companies.db`, and displays live progress, throughput, elapsed time, and ETA.
The scoring worker runs independently, so closing the progress display does not
stop the run.

Reconnect to an existing run:

```bash
./run_us_confidence_scores.py --resume RUN_ID
```

Use `--workers`, `--max-tokens`, `--name`, `--yes`, or `--no-wait` to override
the defaults. Run `./run_us_confidence_scores.py --help` for all options.

## The main prompt

The Prompt page holds the main scoring prompt. New Run starts with it, and changes made there are
for that run only. Every save adds a version (`main_prompts` in `companies.db`); none is ever
overwritten, and each lists the runs that used it word for word. Runs keep their own copy, so a
new version never changes them. `GET /api/prompt` returns the versions, newest first, and
`POST /api/prompt` with `{"prompt": "...", "note": "..."}` saves a new one.

## Subagent runs (scored by an AI assistant instead of OpenRouter)

Choosing **AI Subagents (wait until told)** as the model in Set Run saves the run as
`waiting` and sends nothing to OpenRouter. The user then asks an AI assistant to fill it
in: Claude Code (subagents) or Google Antigravity (agents), or any assistant that can run
`curl`. The steps are the same for each, against the running app on port 3001. Answer each
stock in a fresh context (its own subagent or agent) where the tool allows, so earlier
answers don't sway later ones; an assistant that can't do that may answer them in turn.

1. **Find the run.** `curl -s localhost:3001/api/runs` lists runs, newest first; take the
   one the user named, or the newest with `"model": "subagents"` and `"status": "waiting"`.
2. **Get the prompts.** `curl -s localhost:3001/api/runs/<id>/pending` returns `run`
   (name, prompt) and `pending`: one entry per stock not yet scored, each with `ticker`,
   `name`, `position` and `renderedPrompt`. The rendered prompt already has the company
   filled in (the run's `COMPANY`/`TICKER` keywords replaced), so give each subagent exactly
   that text and nothing else.
3. **Save each answer as soon as it comes back**, not all at the end, so an interruption
   loses nothing:

   ```bash
   curl -s -X POST localhost:3001/api/runs/<id>/results -H 'Content-Type: application/json' \
     -d '{"model": "claude-sonnet-5-5", "results": [{"ticker": "AAPL", "score": 64, "durationMs": 48210, "totalTokens": 31877, "rawResponse": "<the subagent's full answer>"}]}'
   ```

   - `model` is required: the exact model id the answer came from, as the tool names it
     (a Claude id such as `claude-sonnet-5-5` in Claude Code, the Gemini or other model
     picked in Antigravity). Give it once for the batch (as above) or per result; a
     per-result `model` wins. A result without one is rejected with a 400 error, and
     nothing in that batch is saved.
   - Send each answer's time and tokens too: `durationMs` and `totalTokens`, plus
     `inputTokens`/`outputTokens` if known. They fill the Time and Total Tokens columns and
     the run's average tokens and time cards. Send only what was reported or measured,
     never estimates:
     - Claude Code reports `duration_ms` and `total_tokens` when each subagent finishes;
       copy those.
     - If the tool reports no usage (Antigravity may not), time each answer from handing
       over the prompt to getting the reply, and leave the token fields out.
   - Several stocks can go in one `results` list. A single object without the list also
     works, with `model` inside it.
   - Leave out `score` and the last number in `rawResponse` is used.
   - Send `{"ticker": "AAPL", "model": "...", "error": "why"}` for a stock that couldn't be scored.
   - A ticker that isn't in the run is rejected with a 400 error.
   - The reply is the whole run. Read `saved` and `remaining` from it and ignore the rest.
4. **Done when nothing is pending.** Each save takes the stock off the pending list. When
   the last one is saved, the run turns `completed` and shows in Runs like any other.
   To resume after an interruption, repeat step 2: it lists only the stocks still unscored.

Cost stays at zero for these runs, and time and tokens show only where a subagent's usage
was sent. Each result keeps the model that produced it, shown on the run's Model card and
on each stock's Details page.
Reasoning, token limit, low cost mode and the response cache are hidden in the form
because nothing uses them.

### Scoring with bare Claude sessions (cheapest)

```bash
./score_with_claude.py RUN_ID --limit 10
```

Fills a waiting run using the Claude plan, one fresh `claude -p` session per stock that gets
only the run's prompt. A stock takes about 3,000 tokens (about 5 cents at API prices for Opus
5.6 at high effort) instead of about 58,000 for a Claude Code subagent, which also loads tools,
skills, `CLAUDE.md` and recent chat messages that could sway the score. It scores 4 at a time
(`--workers`) and saves each answer as it arrives. `--model` takes a full model id and `--effort`
a level. It stops at a plan limit; run it again to carry on with the stocks still waiting. Needs
a one-time `claude /login` in a terminal. It ignores the `ANTHROPIC_*` variables in the shell
profile, which point `claude` at OpenRouter.

## Count lines of code

Count source lines by module and language:

```bash
./count_lines.py
```

Use `./count_lines.py --json` for machine-readable output.

## Refresh company data

The server refreshes the market cap and price of the top 2,000 companies from
CompaniesMarketCap once each weekday after 5 PM (after the US close), or as soon as it is
running after that if the Mac was asleep: 20 page requests, one every 1.5 seconds. It
checks every 30 minutes, retries a failed refresh after 3 hours, and logs to
`company_refresh.log`. The Companies tab shows when the data was last refreshed.
Companies outside the top 2,000 keep their last values and are ranked after the
refreshed ones; a partial refresh doesn't add or remove companies or touch All US Stocks.

To refresh every company by hand (about 111 pages, 3-4 minutes):

```bash
./fetch_companies_to_db.py --all
```

The command prints progress after each page and only updates `companies.db`
after the complete scrape succeeds. A complete refresh also removes stale
companies that are no longer present in the site's full listing, and rebuilds the
All US Stocks list. It refuses to save a listing under 90% of the saved one (a scrape cut
short would otherwise delete most companies); add `--force` if the listing really shrank.
`--pause` sets the seconds between pages (default 1.5).

All US Stocks leaves out tickers with an exchange suffix (such as `.L` or `.ME`): the site
labels some foreign listings as USA. Runs hide stocks that have left the listing or are such
foreign listings, name them in a small note (hover it for each reason), and leave them out of
portfolios.

### US exchange listings (SEC)

CompaniesMarketCap keeps companies after a buyout or merger (at a frozen price), and the
daily refresh only reaches its top 2,000, so it can't tell when a US stock stops trading.
Once a day the server downloads the SEC's ticker file
(`company_tickers_exchange.json`, one request, with `SEC_CONTACT` from `.env` in the
User-Agent as the SEC asks) into `data/sec_listings.json`. A US stock whose ticker is not on
it (delisted, merged, bought out or not SEC-registered), or is listed only over the counter,
is hidden from runs like the cases above, and kept out everywhere else too: new runs,
extensions, stock lists (All US Stocks included; a member that stops trading drops out), the
Companies tab, and adding it to a list by ticker (refused with the reason). A failed
download keeps the last file; before any file is saved nothing is hidden this way.

### Sectors and industries (run page, Industries tab)

The Industries tab groups a run's scored stocks by sector or industry: average and median score against
the run, spread, share in the top half and top 25%, highest and lowest stock, and how much of the
differences between scores the grouping explains. It uses one sector (of 11) and one industry (of ~145)
per stock from Yahoo Finance, saved in `company_sectors` by `fetch_sectors_to_db.py`: one screener query
per industry for US-listed stocks (~250 requests, 0.7 s apart), then one request for each scored stock
still missing. The server runs it weekly; opening the tab contacts nobody. `--missing-only` fills in
newly scored foreign stocks at once. A portfolio's Industries tab uses the same data: its weight in each
sector or industry against weighting the same companies by market cap. The tags below overlap and miss about a quarter of stocks, so they
are used only for the Industry column and search.

### Beta (Funds page, portfolios and every stock table)

Beta is how much a stock has moved with the market: 1 is the same, 2 twice as much. A fund, index or
portfolio's beta is its stocks' average by weight, over the stocks that have one (new listings don't);
cash, bonds, ETFs and short positions are not counted. The S&P 500 worked out the same way comes to
about 1.1, not 1, so it is shown next to it.

The betas come from Yahoo Finance, saved in `company_betas` by `fetch_betas_to_db.py`: every stock in
the app in about 30 requests of 400, 2 seconds apart. The server runs it weekly, logging to
`fund_refresh.log`; opening a page contacts nobody. Values beyond 10 either way are dropped, because
Yahoo gives some tiny stocks nonsense.

### Industry tags

CompaniesMarketCap has no single industry field; it tags companies with categories
(Semiconductors, Banks, Software, AI ...), each with its own ranking pages. About once a
week the server reads every page of the 40 industry categories, 1.5 seconds apart (a few
hundred requests, several minutes), and saves the tags in `companies.db`, logging to
`industry_refresh.log`. Nothing is saved unless every category was read. A company can
have several tags (shown most specific first, broad ones such as Tech and AI last), and many
smaller companies have none. Runs and the Companies tab show them in an Industry column,
which can be sorted and searched. To refresh by hand:

```bash
./fetch_industries_to_db.py
```

### Short conclusions

The Conclusion column can show a version of 50 words or fewer instead of the model's own (about
100). Only the text in the table changes: the full answer, its original conclusion and the score
stay as they were. Bare Claude Opus 5.6 sessions on the Claude plan write them, 20 conclusions per
session and five sessions at a time; 100 take about 35 seconds and 2% of a Pro plan's 5-hour limit:

```bash
./shorten_conclusions.py RUN_ID --claude
```

Without `--claude` it uses a free OpenRouter model (`nvidia/nemotron-3-ultra-550b-a55b:free`), 10 per
request. The texts are a little barer, and without OpenRouter credits the free models allow 50
requests a day; when they run out it stops. A text that is too long, cut off or has a number the
original lacks is asked for again. Either way it only does what is missing, so run it again after
extending a run or scoring stocks again.

### Fund holdings

The Funds page's holdings come from Dataroma: what each fund owned at the end of the last
reported quarter. Once a week the server reads the fund list and every fund's pages, about 100
requests 2 seconds apart (4 minutes), and saves them in `companies.db`, logging to
`fund_refresh.log`. A fund that can't be read in full keeps its last holdings. Picking a run or
opening a fund never contacts Dataroma. The data is for personal use; Dataroma does not allow
republishing it.

Managers Dataroma does not follow (so far Tandem Investment Advisors) are listed in `EXTRA_FUNDS`
in `fetch_funds_to_db.py` and read from Blarkad's copies of their 13F filings: two requests a week
each, and one per past quarter the first time. To add one, put its Blarkad page there and run
`--fund`. To refresh by hand:

```bash
./fetch_funds_to_db.py            # everything
./fetch_funds_to_db.py --history  # only past quarters that are missing
./fetch_funds_to_db.py --fund TANDEM  # one of the extra funds
```

"Score Over Time" (a tab on the Funds page and on each fund) and the "Score Change" columns apply the
run's scores to what each fund held in past quarters, back to 2006 at most. Dataroma keeps the 20
biggest holdings and their weights for each quarter on one page per fund, read once a quarter (83
requests) into `fund_history`. The scores are today's, so an old quarter is judged with hindsight;
companies that no longer exist have no score, and quarters with too little scored are left out. The
last point can differ a little from the table's score, which counts every holding.

### Fund returns

The return columns on the Funds page come from `fund_returns.json`, collected by hand in December
2026: 70 of the 84 funds have published something. Each figure is a yearly average with what it
covers, its period and its source, and clicking it opens the source. They are not all alike:

- Mutual funds are after fees, to the end of September 2026, from Schwab's fund pages. Before-fee
  figures come from the same firm's separate accounts, which can differ a little from the fund.
- Hedge funds publish little, so many figures are old or second-hand. Old ones are grey, and
  the Return Notes column says "Fees not stated" where a source does not say. These sit in the After Fees columns.
- Berkshire and Fairfax are share price returns, as shareholders pay no fund fee.
- Returns are in dollars unless a currency is shown.

The "vs US Market" columns subtract what the whole US stock market returned over the same months:
Vanguard's total market fund with dividends (VTI, or VTSMX before 2001), and before May 1992 Kenneth
French's series of every US stock. They use the after-fee return, or the before-fee one when that is all
there is, and the market in the fund's own currency. Where only a start or end year is known, whole
years are compared.

"Average beat of funds #" averages those columns for the funds numbered in that range, in whatever
order the table is sorted. Funds without a return are left out, and the count says how many had one.

The Top Half and Bottom Half tiles split the funds shown by score and average how much each half beat
the US market by, over the funds that have a return.

Nothing refreshes them. To update one, edit the file, then fill in the market's returns again:

```bash
./add_market_returns.py
```

### Index members

The members and weights of the S&P 500, 400 and 600 and the Russell 2000 come from the holdings
files of the iShares ETFs that track them (IVV, IJH, IJR, IWM). The server downloads the four files
once a week, 2 seconds apart, into `companies.db`, logging to `fund_refresh.log`. An index that
can't be read in full keeps its last members. To refresh by hand:

```bash
./fetch_indexes_to_db.py
```

### Company descriptions

A Description column (runs and the Companies tab) says what each of the top 2,000 US
companies does in 50 words or fewer, shown in full on taller rows. The text comes from
Meta's Muse Ember 1.1 through OpenRouter, using its free variant
(`meta/muse-ember-1.1:free`, $0 per token) and the `OPENROUTER_KEY` in `.env`. Each request
covers 20 companies and requests go 4 seconds apart, under the free tier's 20 a minute;
all 2,000 take about 100 requests and half an hour. Descriptions are saved in
`companies.db` and never asked for again. About once a day the server asks only for
companies that are new to the top 2,000 and have none yet (usually a request or two),
logging to `description_refresh.log`. Opening a page never contacts OpenRouter.

```bash
./fetch_descriptions_to_db.py          # fill in missing ones
./fetch_descriptions_to_db.py --redo   # rewrite all 2,000
./fetch_descriptions_to_db.py --claude --limit 200   # top 2,000 of any country, by Claude Opus 5.6
```

`--claude` replaces the free model's text with Claude Opus 5.6's (bare sessions on the Claude plan, 20
companies each), biggest companies first and any country. Run it again to carry on where it stopped.

## Read-only IBKR cash

Install `python3 -m pip install -r requirements.txt`. Keep TWS logged in with
Socket Clients enabled, Read-Only API checked, and port 7496. **All cash** on the
IBKR export view fills the USD budget from the lower of CashBalance and
AvailableFunds. It requires exactly one account and USD balances. No fees are
reserved. Click **Fetch prices & calculate shares** after loading cash.
The integration requests account data only and never submits orders.

Enable **Balance purchases against my current positions (buy only)** to read
TWS positions before sizing. The budget tops up underweight target US holdings,
using fresh source prices and normalized eligible target weights. No sells are
created; non-target positions and pending orders are not included. Incomplete
position reads or short target holdings stop calculation.

## Portfolio financials

A portfolio's Financials tab adds up its holdings' reported numbers (revenue, profit, cash flow,
dividends, debt...) for the last 12 months and past years, with P/E, P/S and yields: either the part
the invested money owns, or whole companies. Growth and Margins checkboxes show each line's change on
the year and its percent of revenue (of total assets on the balance sheet). `portfolio_financials.py` reads the SEC Financials app's
shared store (`../sec_financials/data/all_companies.db`, refreshed weekly by that app), so opening the
tab makes no web requests.
