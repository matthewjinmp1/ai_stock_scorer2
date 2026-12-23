// Superinvestor funds scored with a run. /funds.html lists every fund with its weighted average
// score; /funds.html?fund=BRK shows one fund's stocks. Stock indexes work the same way under codes
// such as ^SP500. The server does the matching (funds.py).
import { DataTable } from "./data-table.js";
import { escapeHtml, fetchJson, industryCell, mountHeader, searchMatches, timeAgo, watchForReload } from "./common.js";

mountHeader({ active: "funds" });
watchForReload();

const $ = (selector) => document.querySelector(selector);
const params = new URLSearchParams(window.location.search);
const fundCode = params.get("fund");
const isIndex = Boolean(fundCode?.startsWith("^"));
const RUN_KEY = "funds-run"; // the run last picked, shared by the list and the fund pages
const COVERAGE_KEY = "funds-minimum-scored";
const RANGE_KEY = "funds-average-range";
const SORT_KEY = fundCode ? "fund-holdings-sort" : "funds-sort";

function stored(key, fallback = null) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch (_error) { return fallback; }
}
function store(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch (_error) {}
}

const has = (value) => value !== null && value !== undefined && Number.isFinite(Number(value));
const one = (value) => has(value) ? Number(value).toFixed(1) : "--";
const plain = (value) => has(value) ? Number(value).toLocaleString(undefined, { maximumFractionDigits: 1 }) : "--";
const percent = (value) => {
  if (!has(value)) return "--";
  return value > 0 && value < 0.1 ? "<0.1%" : `${plain(value)}%`;
};
function dollars(value) {
  if (!(value > 0)) return "--";
  const [size, suffix] = [[1e12, "T"], [1e9, "B"], [1e6, "M"], [1e3, "K"]].find(([unit]) => value >= unit) || [1, ""];
  return `$${Number((value / size).toPrecision(3)).toLocaleString()}${suffix ? ` ${suffix}` : ""}`;
}
const strong = (value) => `<strong>${value}</strong>`;

function pageUrl(fund, run) {
  const query = new URLSearchParams();
  if (fund) query.set("fund", fund);
  if (run) query.set("run", run);
  const search = query.toString();
  return `/funds.html${search ? `?${search}` : ""}`;
}

let data = null;
let rows = [];
let sort = stored(SORT_KEY, fundCode ? { key: "weight", direction: "desc" } : { key: "score", direction: "desc" });

function stockCell(stock) {
  if (!stock) return "--";
  return `${escapeHtml(stock.ticker)} <span class="funds-aside">${has(stock.score) ? plain(stock.score) : "not scored"}</span>`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const monthYear = (date) => date.length > 4 ? `${MONTHS[Number(date.slice(5)) - 1]} ${date.slice(0, 4)}` : date;
// Over a year and a half behind is an old record, so the figure is greyed.
const isOld = (end) => !end || new Date(end.length > 4 ? `${end}-28` : `${end}-12-28`) < Date.now() - 1.5 * 365.25 * 86400e3;

// One published return. The figure links to its source; its period has a column of its own.
function returnCell(figure) {
  if (!figure) return "--";
  const title = [
    `${figure.of}${figure.end ? `, to ${monthYear(figure.end)}` : ""}.`, figure.note,
    figure.fees_unstated && "The source does not say if fees are taken out.", "Click for the source.",
  ].filter(Boolean).join(" ");
  return `<a class="fund-return${isOld(figure.end) ? " old" : ""}" href="${escapeHtml(figure.source)}" target="_blank" rel="noopener" title="${escapeHtml(title)}">${one(figure.value)}%</a>`;
}

function periodCell(figure, sinceStart) {
  if (!figure) return "--";
  const startYear = figure.start?.slice(0, 4), endYear = figure.end?.slice(0, 4);
  const text = !sinceStart ? monthYear(figure.end)
    : !endYear ? `Since ${startYear}` : startYear ? `${startYear}–${endYear}` : `To ${endYear}`;
  return `<span class="funds-aside">${escapeHtml(text)}</span>`;
}

// Yearly return minus the whole US stock market's over the same months. After fees where that is
// published, since an investor chose between the fund and the market; else before fees.
function versusMarket(returns, span) {
  const kind = [`${span}_after`, `${span}_before`].find((key) => returns?.[key]);
  const figure = returns?.[kind];
  return figure && has(figure.market) ? { ...figure, kind, points: Math.round((figure.value - figure.market) * 10) / 10 } : null;
}

const beatText = (points, title = "") =>
  `<span class="${points > 0 ? "change-up" : points < 0 ? "change-down" : ""}"${title && ` title="${escapeHtml(title)}"`}>${points > 0 ? "+" : points < 0 ? "−" : ""}${Math.abs(points).toFixed(1)}%</span>`;

function versusCell(versus) {
  if (!versus) return "--";
  const { points } = versus;
  const fees = versus.fees_unstated ? "fees not stated" : versus.kind.endsWith("after") ? "after fees" : "before fees";
  const title = `${one(versus.value)}% a year (${fees}) against ${one(versus.market)}% for the whole US stock market${versus.currency ? ` in ${versus.currency}` : ""} over the same months.`;
  return beatText(points, title);
}

function returnNotes(returns) {
  const figures = Object.values(returns || {});
  return [
    ["since", "ten"].some((span) => versusMarket(returns, span)?.kind.endsWith("before")) && "Market compared before fees",
    figures.some((figure) => figure.fees_unstated) && "Fees not stated",
    ...new Set(figures.map((figure) => figure.currency && `In ${figure.currency}`)),
  ].filter(Boolean).join(", ");
}

const RETURNS = [
  ["since_after", "Since Start, After Fees", "Period, After Fees", "Since Start vs US Market"],
  ["since_before", "Since Start, Before Fees", "Period, Before Fees"],
  ["ten_after", "10 Years, After Fees", "10 Years To, After Fees", "10 Years vs US Market"],
  ["ten_before", "10 Years, Before Fees", "10 Years To, Before Fees"],
];
const RETURN_COLUMNS = [
  ...RETURNS.flatMap(([key, label, periodLabel, versusLabel]) => [
    { key, label, sortKey: key, render: (fund) => returnCell(fund.returns?.[key]) },
    { key: `${key}_period`, label: periodLabel, sortKey: `${key}_period`, render: (fund) => periodCell(fund.returns?.[key], key.startsWith("since")) },
    ...(versusLabel ? [{ key: `${key}_versus`, label: versusLabel, sortKey: `${key}_versus`, render: (fund) => versusCell(versusMarket(fund.returns, key.split("_")[0])) }] : []),
  ]),
  { key: "return_notes", label: "Return Notes", sortKey: "return_notes", render: (fund) => `<span class="funds-aside">${escapeHtml(fund.return_notes || "--")}</span>` },
];

const fundColumns = [
  { key: "position", label: "#", render: (_fund, index) => index + 1 },
  { key: "name", label: "Fund", sortKey: "name", render: (fund) =>
    `<a class="company-name" href="${escapeHtml(pageUrl(fund.code, data.run_id))}">${escapeHtml(fund.name)}</a>` },
  { key: "score", label: "Weighted Score", sortKey: "score", render: (fund) => strong(one(fund.score)) },
  { key: "simple_score", label: "Simple Average", sortKey: "simple_score", render: (fund) => one(fund.simple_score) },
  ...RETURN_COLUMNS,
  { key: "above_50_share", label: "In Stocks 50+", sortKey: "above_50_share", render: (fund) => percent(fund.above_50_share) },
  { key: "scored_share", label: "Fund Scored", sortKey: "scored_share", render: (fund) => percent(fund.scored_share) },
  { key: "scored_count", label: "Stocks Scored", sortKey: "scored_count", render: (fund) => `${plain(fund.scored_count)} of ${plain(fund.stock_count)}` },
  { key: "top", label: "Biggest Holding", sortKey: "top_weight", render: (fund) => fund.top
    ? `${escapeHtml(fund.top.ticker)} <span class="funds-aside">${percent(fund.top.weight)}</span>` : "--" },
  { key: "best", label: "Best Score", sortKey: "best_score", render: (fund) => stockCell(fund.best) },
  { key: "worst", label: "Worst Score", sortKey: "worst_score", render: (fund) => stockCell(fund.worst) },
  { key: "value", label: "Portfolio Value", sortKey: "value", render: (fund) => dollars(fund.value) },
  { key: "period", label: "Holdings As Of", sortKey: "date", render: (fund) => escapeHtml(fund.portfolio_date) },
  { key: "source", label: "Source", cellClass: "search-cell", render: (fund) =>
    `<a class="details-link" href="${escapeHtml(fund.url)}" target="_blank" rel="noopener" title="Open on Dataroma">Dataroma</a>` },
];

const holdingColumns = [
  { key: "position", label: "#", render: (_holding, index) => index + 1 },
  { key: "name", label: "Company", sortKey: "name", render: (holding) => {
    const logo = holding.logo ? `<img class="logo" src="${escapeHtml(holding.logo)}" alt="" loading="lazy" onerror="this.style.visibility='hidden'" />` : `<span class="funds-no-logo"></span>`;
    return `<div class="company-cell">${logo}<div><strong class="company-name">${escapeHtml(holding.name)}</strong><span class="ticker">${escapeHtml(holding.ticker)}</span></div></div>`;
  } },
  { key: "weight", label: "Weight", sortKey: "weight", render: (holding) => percent(holding.weight) },
  { key: "score", label: "Score", sortKey: "score", render: (holding) => has(holding.score) ? strong(plain(holding.score)) : `<span class="funds-aside">Not scored</span>` },
  { key: "value", label: "Value", sortKey: "value", render: (holding) => dollars(holding.value) },
  { key: "activity", label: "Last Quarter's Move", sortKey: "activity", render: (holding) => {
    if (!holding.activity) return "--";
    return `<span class="${/^(add|buy)/i.test(holding.activity) ? "change-up" : "change-down"}">${escapeHtml(holding.activity)}</span>`;
  } },
  { key: "industry", label: "Industry", sortKey: "industry", render: (holding) => industryCell(holding.industry) },
  { key: "answer", label: "Answer", cellClass: "search-cell", render: (holding) => holding.run_ticker
    ? `<a class="details-link" href="/response.html?run=${data.run_id}&ticker=${encodeURIComponent(holding.run_ticker)}">Open</a>` : "--" },
];

// An index has no quarterly moves, and its stocks' values are only those of the ETF it is read from.
const stockColumns = isIndex ? holdingColumns.filter((column) => !["value", "activity"].includes(column.key)) : holdingColumns;
const layoutKey = isIndex ? "index-stocks" : fundCode ? "fund-holdings" : "funds";

const TEXT_SORTS = ["name", "activity", "industry", "return_notes"];
const table = new DataTable({
  table: $("#fundsTable"),
  body: $("#fundsRows"),
  selector: $("#fundsColumnSelector"),
  selectorOptions: $("#fundsColumnSelectorOptions"),
  resetColumnsButton: $("#resetFundsColumnsButton"),
  resetOrderButton: $("#resetFundsColumnOrderButton"),
  storageKey: `${layoutKey}-columns`,
  orderStorageKey: `${layoutKey}-column-order`,
  widthStorageKey: `${layoutKey}-column-widths`,
  statusElement: $("#fundsStatus"),
  onSort: (key) => {
    sort = sort.key === key
      ? { key, direction: sort.direction === "asc" ? "desc" : "asc" }
      : { key, direction: TEXT_SORTS.includes(key) ? "asc" : "desc" };
    store(SORT_KEY, sort);
    renderTable();
  },
  columns: fundCode ? stockColumns : fundColumns,
});

// Empty cells stay at the bottom whichever way the column is sorted.
function compareRows(left, right) {
  const a = left[sort.key], b = right[sort.key];
  const emptyA = a === null || a === undefined || a === "", emptyB = b === null || b === undefined || b === "";
  if (emptyA || emptyB) return emptyA - emptyB;
  const order = typeof a === "string" ? a.localeCompare(b, undefined, { sensitivity: "base", numeric: true }) : a - b;
  return (sort.direction === "asc" ? order : -order) || (right.value || 0) - (left.value || 0);
}

function renderTable() {
  if (!data) return;
  const query = $("#fundsSearchInput").value.trim();
  const minimum = fundCode ? 0 : Number($("#fundsCoverageSelect").value);
  const matching = rows.filter((row) => fundCode
    ? searchMatches(query, row.name, row.ticker, row.industry) : searchMatches(query, row.name));
  const shown = matching.filter((row) => fundCode || row.scored_share >= minimum).sort(compareRows);
  table.setSortState(sort);
  table.setRows(shown, {
    emptyMessage: !rows.length ? (fundCode ? "No holdings saved for this fund." : "No funds saved yet. The first download takes about four minutes.")
      : fundCode ? "No stocks match this search." : "No funds match.",
  });
  const hidden = matching.length - shown.length;
  const notes = [];
  if (!fundCode) {
    notes.push(`${plain(shown.length)} ${shown.length === 1 ? "fund" : "funds"}`);
    if (hidden) notes.push(`${hidden} hidden with less than ${minimum}% scored`);
    if (data.fetched_at) notes.push(`holdings refreshed ${timeAgo(data.fetched_at)}`);
    if (data.refreshing) notes.push("refreshing now");
    else if (data.refresh_error) notes.push(`last refresh failed: ${data.refresh_error}`);
  } else {
    notes.push(`${plain(shown.length)} ${shown.length === 1 ? "stock" : "stocks"}`);
  }
  $("#fundsStatus").textContent = notes.join(" · ");
  if (!fundCode) { renderTiles(shown); renderRange(shown); }
}

function tile(label, value, note) {
  return `<article class="metric-card"><span>${label}</span><strong>${value}</strong><small class="metric-note">${note}</small></article>`;
}

// How closely the weighted score goes with beating the market (1 always, 0 no link, -1 the opposite).
function marketLinkTile(shown, key, label, span) {
  const pairs = shown.filter((fund) => has(fund.score) && has(fund[key])).map((fund) => [fund.score, fund[key]]);
  const mean = (index) => pairs.reduce((sum, pair) => sum + pair[index], 0) / pairs.length;
  const [x, y] = [mean(0), mean(1)];
  const sum = (term) => pairs.reduce((total, [a, b]) => total + term(a - x, b - y), 0);
  const spread = Math.sqrt(sum((a) => a * a) * sum((_a, b) => b * b));
  const value = pairs.length >= 10 && spread ? sum((a, b) => a * b) / spread : null; // fewer says nothing
  return tile(label, value === null ? "--" : value.toFixed(2).replace("-", "−"),
    value === null ? "Too few funds with returns" : `Correlation ${span}, ${plain(pairs.length)} funds. 0 is no link, 1 is perfect`);
}

// The average beat of the funds numbered from-to in the # column, as the table is sorted now.
function renderRange(shown) {
  const typed = ["#fundsRangeFrom", "#fundsRangeTo"].map((id) => Math.floor(Number($(id).value)) || 0);
  const result = $("#fundsRangeResult");
  if (!typed.some((value) => value > 0)) { result.innerHTML = ""; return; }
  const [first, last] = [typed[0] > 0 ? typed[0] : 1, typed[1] > 0 ? typed[1] : shown.length].sort((a, b) => a - b);
  const picked = shown.slice(first - 1, last);
  const average = (key, label) => {
    const beats = picked.map((fund) => fund[key]).filter(has);
    if (!beats.length) return `${label} <span class="funds-aside">no returns</span>`;
    const points = Math.round(beats.reduce((sum, beat) => sum + beat, 0) / beats.length * 10) / 10;
    return `${label} ${beatText(points)} <span class="funds-aside">(${plain(beats.length)} of ${plain(picked.length)} funds)</span>`;
  };
  result.innerHTML = picked.length
    ? `${average("since_after_versus", "Since start")} · ${average("ten_after_versus", "10 years")}`
    : `<span class="funds-aside">The table has ${plain(shown.length)} funds</span>`;
}

function renderTiles(shown) {
  if (fundCode) {
    const fund = data.fund;
    $("#fundsTiles").innerHTML = [
      tile("Weighted Average Score", one(fund.score), `The whole run, market cap weighted: ${one(data.market_score)}`),
      tile("Simple Average", one(fund.simple_score), "Every scored stock counted the same"),
      tile("In Stocks 50+", percent(fund.above_50_share), isIndex ? "Of the scored part, by weight" : "Of the scored money"),
      tile(isIndex ? "Index Scored" : "Fund Scored", percent(fund.scored_share), `${plain(fund.scored_count)} of ${plain(fund.stock_count)} stocks are in this run`),
      ...(isIndex ? [] : [tile("Portfolio Value", dollars(fund.value), `As of ${escapeHtml(fund.portfolio_date)}`)]),
    ].join("");
    return;
  }
  const scored = shown.filter((fund) => has(fund.score));
  const average = scored.length ? scored.reduce((sum, fund) => sum + fund.score, 0) / scored.length : null;
  const ahead = scored.filter((fund) => fund.score > data.market_score).length;
  const runSize = data.runs.find((run) => run.id === data.run_id)?.scored;
  const top = scored.reduce((best, fund) => (!best || fund.score > best.score ? fund : best), null);
  $("#fundsTiles").innerHTML = [
    tile("Average Fund", one(average), `Weighted score, ${plain(scored.length)} funds below`),
    tile("Market Cap Weighted Run Score", one(data.market_score), `All ${plain(runSize)} stocks in the run, like an index fund`),
    tile("Funds Above The Run", `${plain(ahead)} of ${plain(scored.length)}${scored.length ? ` <span class="funds-aside">(${Math.round(ahead / scored.length * 100)}%)</span>` : ""}`, "Beat the market cap weighted run score"),
    tile("Top Fund", top ? one(top.score) : "--", top ? escapeHtml(top.name) : ""),
    marketLinkTile(shown, "since_after_versus", "Score vs Beating Market", "since each fund's start"),
    marketLinkTile(shown, "ten_after_versus", "Score vs Beating Market, 10Y", "over 10 years"),
  ].join("");
}

// Under half scored, an index's average only describes its biggest stocks, so it is greyed.
function renderIndexes() {
  $("#indexTiles").hidden = !data.indexes.length;
  $("#indexTiles").innerHTML = data.indexes.map((index) => {
    const thin = index.scored_share < 50;
    const coverage = `${plain(index.scored_count)} of ${plain(index.stock_count)} scored`;
    return `<a class="metric-card${thin ? " thin-coverage" : ""}" href="${escapeHtml(pageUrl(index.code, data.run_id))}"
      title="${percent(index.scored_share)} of the index by weight is scored. Members as of ${escapeHtml(index.portfolio_date)}">
      <span>${escapeHtml(index.name)}</span><strong>${one(index.score)}</strong>
      <small class="metric-note">Simple average ${one(index.simple_score)}<br>${thin ? `Only ${coverage}` : coverage}</small></a>`;
  }).join("");
}

function runLabel(run) {
  const model = run.model === "subagents" ? "AI Subagents" : run.model;
  return `#${run.id} ${run.name || "Untitled"} · ${model} · ${plain(run.scored)} ${run.scored === 1 ? "stock" : "stocks"}`;
}

let requested = 0;
async function load(runId) {
  const request = ++requested;
  const query = runId ? `?run=${encodeURIComponent(runId)}` : "";
  let payload;
  try {
    payload = await fetchJson(`/api/funds${fundCode ? `/${encodeURIComponent(fundCode)}` : ""}${query}`);
  } catch (error) {
    if (request === requested) {
      $("#fundsStatus").textContent = error.message;
      if (!data) table.setRows([], { emptyMessage: "Funds are unavailable." });
    }
    return;
  }
  if (request !== requested) return; // another run was picked meanwhile
  data = payload;
  rows = fundCode ? payload.holdings : payload.funds.map((fund) => ({
    ...fund, top_weight: fund.top?.weight, best_score: fund.best?.score, worst_score: fund.worst?.score,
    date: Date.parse(fund.portfolio_date) || null,
    ...Object.fromEntries(RETURNS.flatMap(([key]) => {
      const figure = fund.returns?.[key];
      return [[key, figure?.value], [`${key}_period`, figure?.end && `${figure.end} ${figure.start || ""}`]]; // newest end first
    })),
    since_after_versus: versusMarket(fund.returns, "since")?.points,
    ten_after_versus: versusMarket(fund.returns, "ten")?.points,
    return_notes: returnNotes(fund.returns),
  }));
  const select = $("#fundsRunSelect");
  select.innerHTML = payload.runs.map((run) => `<option value="${run.id}">${escapeHtml(runLabel(run))}</option>`).join("");
  select.value = String(payload.run_id ?? "");
  window.history.replaceState(null, "", pageUrl(fundCode, payload.run_id));
  if (fundCode) {
    document.title = `${payload.fund.name} - Funds`;
    $("#fundsTitle").textContent = payload.fund.name;
    $("#fundsIntro").innerHTML = `Stocks ${isIndex ? "in the index" : "held"} on ${escapeHtml(payload.fund.portfolio_date)}, from <a href="${escapeHtml(payload.fund.url)}" target="_blank" rel="noopener">${isIndex ? `the iShares ETF that tracks the index (${escapeHtml(payload.fund.etf)})` : "Dataroma"}</a>. Stocks the run did not score are left out of the averages.`;
    $("#fundsBackLink").href = pageUrl(null, payload.run_id);
    renderTiles();
  } else {
    renderIndexes();
  }
  renderTable();
}

$("#fundsBack").hidden = !fundCode;
$("#fundsCoverageField").hidden = Boolean(fundCode);
$("#fundsRangeField").hidden = Boolean(fundCode);
[$("#fundsRangeFrom").value, $("#fundsRangeTo").value] = stored(RANGE_KEY, ["", ""]);
for (const input of [$("#fundsRangeFrom"), $("#fundsRangeTo")]) {
  input.addEventListener("input", () => {
    store(RANGE_KEY, [$("#fundsRangeFrom").value, $("#fundsRangeTo").value]);
    renderTable();
  });
}
$("#fundsSearchLabel").textContent = fundCode ? "Search stocks" : "Search funds";
$("#fundsSearchInput").placeholder = fundCode ? "Company, ticker or industry" : "Manager or firm";
if (!fundCode) {
  $("#fundsIntro").innerHTML = `Each fund's stocks scored with the run you pick, counted by how much of the fund they are. Holdings come from <a href="https://www.dataroma.com/m/managers.php" target="_blank" rel="noopener">Dataroma</a>, once a week. Returns are yearly averages each fund published, collected in December 2026. Their periods differ, and old records are grey. The US market is Vanguard's total stock market fund (VTI) over each fund's own period.`;
}
$("#fundsCoverageSelect").value = String(stored(COVERAGE_KEY, 50));
if (!$("#fundsCoverageSelect").value) $("#fundsCoverageSelect").value = "50";
$("#fundsCoverageSelect").addEventListener("change", (event) => {
  store(COVERAGE_KEY, Number(event.target.value));
  renderTable();
});
$("#fundsSearchInput").addEventListener("input", renderTable);
$("#fundsRunSelect").addEventListener("change", (event) => {
  store(RUN_KEY, Number(event.target.value));
  load(event.target.value);
});

await table.initialize();
await load(params.get("run") || stored(RUN_KEY));
