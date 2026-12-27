// Every column a stock can have, shared by every table that lists stocks. A table keeps its own
// columns and gets the ones it lacks from here, switched off until picked in its Columns menu.
// Their values come from /api/stock-info, asked only once one of them is showing (or sorted by).
import { descriptionCell, escapeHtml, formatUsd, industryCell, localAppUrl, secLookupUrl } from "./common.js";

const isMissing = (value) => value === null || value === undefined || value === "" || Number.isNaN(value);
const dash = (format) => (value) => isMissing(value) ? "--" : format(value);
const number = (digits) => dash((value) => Number(value).toLocaleString(undefined, { maximumFractionDigits: digits }));
const percent = (digits) => dash((value) => `${number(digits)(value)}%`);
const plain = dash(escapeHtml);
/** "$1,234.50" as 1234.5, so prices sort by size. */
export const priceNumber = (price) => isMissing(price) ? null : Number(String(price).replace(/[^0-9.]/g, "")) || null;

export function marketCapText(value) {
  if (!(value > 0)) return "--";
  const [size, suffix] = [[1e12, " T"], [1e9, " B"], [1e6, " M"]].find(([unit]) => value >= unit) || [1, ""];
  return `$ ${number(2)(value / size)}${suffix}`;
}

export function externalLink(url, label, title = "") {
  return `<a class="details-link" href="${escapeHtml(url)}" target="_blank" rel="noopener" data-external-link${title ? ` title="${escapeHtml(title)}"` : ""}>${escapeHtml(label)}</a>`;
}
export const searchLink = (ticker, name) => externalLink(`https://www.google.com/search?q=${encodeURIComponent(`what does ${name} (ticker: ${ticker}) do`)}`, "Search");
export const chartLink = (ticker) => externalLink(`https://www.google.com/search?q=${encodeURIComponent(`${ticker} stock`)}`, "Chart");
export const dashboardLink = (ticker) => externalLink(localAppUrl(3000, `/?ticker=${encodeURIComponent(ticker)}`), "Dashboard", "Open stock dashboard");
export const secLink = (ticker) => externalLink(secLookupUrl(ticker), "SEC", "Open in SEC Lookup");

// A conclusion opens in a full-width row below its stock.
export const conclusionButton = (ticker, open) =>
  `<button class="details-link" type="button" data-conclusion-ticker="${escapeHtml(ticker)}" aria-expanded="${open}">${open ? "Hide" : "Conclusion"}</button>`;

/** Conclusion text as paragraphs, with **bold** kept. */
export function conclusionDetail(name, text) {
  const paragraphs = String(text).trim().split(/\n\s*\n/).map((paragraph) =>
    `<p>${escapeHtml(paragraph.trim()).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/\n/g, "<br>")}</p>`);
  return `<div class="conclusion-text"><span>${escapeHtml(name)} · conclusion</span>${paragraphs.join("")}</div>`;
}

// `run` columns come from a scoring run. `field` is the value in /api/stock-info (default: the key)
// and what the column sorts by; a column with a `link` needs no data and does not sort.
const DEFINITIONS = [
  { key: "rank", label: "Rank", run: true, sortFirst: "asc", format: number(0) },
  { key: "score", label: "Score", run: true, format: dash((value) => `<strong>${number(4)(value)}</strong>`) },
  { key: "scorePercentile", label: "Score Percentile", run: true, format: percent(0) },
  { key: "confidence", label: "Confidence", format: number(4) },
  { key: "capRank", label: "Market Cap Rank", sortFirst: "asc", format: number(0) },
  { key: "marketCap", label: "Market Cap", format: marketCapText },
  { key: "price", label: "Price", field: (stock) => priceNumber(stock.price), format: (_value, stock) => plain(stock.price) },
  { key: "beta", label: "Beta", format: dash((value) => value.toFixed(2)) },
  { key: "industry", label: "Industry", sortFirst: "asc", format: industryCell },
  { key: "description", label: "Description", sortable: false, format: descriptionCell },
  { key: "country", label: "Country", sortFirst: "asc", format: plain },
  { key: "model", label: "Model", run: true, sortFirst: "asc", format: plain },
  { key: "input", label: "Input", run: true, format: number(0) },
  { key: "response", label: "Response", run: true, format: number(0) },
  { key: "reasoning", label: "Reasoning", run: true, format: number(0) },
  { key: "total", label: "Total Tokens", run: true, format: number(0) },
  { key: "budget", label: "Budget Used", run: true, format: percent(1) },
  { key: "time", label: "Time", run: true, format: dash((value) => `${(value / 1000).toFixed(2)}s`) },
  { key: "cost", label: "Cost", run: true, format: (value) => formatUsd(value) },
  { key: "conclusion", label: "Conclusion", run: true, sortable: false, cellClass: "search-cell" },
  { key: "search", label: "Search", cellClass: "search-cell", link: searchLink },
  { key: "chart", label: "Price Chart", cellClass: "search-cell", link: chartLink },
  { key: "dashboard", label: "Stock Dashboard", cellClass: "search-cell", link: dashboardLink },
  { key: "sec", label: "SEC Lookup", cellClass: "search-cell", link: secLink },
  { key: "actions", label: "Details", run: true, sortable: false, cellClass: "search-cell",
    format: (_value, stock, ticker, runId) => isMissing(stock.score) ? "--"
      : `<a class="details-link" href="/result.html?run=${encodeURIComponent(runId)}&ticker=${encodeURIComponent(ticker)}">Details</a>` },
];

/**
 * The stock columns a table lacks.
 *   existing  keys the table already has (it keeps its own version of those)
 *   ticker    row => ticker; name: row => company name
 *   own       row => values the row carries itself, used before the looked-up ones (a run's saved price)
 *   runId     () => the run its scores come from; leave out where the table has no run, and the
 *             newest full run is used, with "Run" put before Rank, Score and Score Percentile
 *   runColumns  false leaves the run's columns out
 *   allRows   () => every row, when the table is only handed one page of them
 *   refresh   redraws the table once values arrive (default: the table does it itself)
 * Pass `columns` and `rowDetail` to the DataTable, then call attach(table).
 */
export function createStockColumns({ existing = [], ticker = (row) => row.ticker, name = (row) => row.name, own = () => null,
  runId = null, runColumns = true, allRows = null, refresh = null }) {
  const found = new Map(); // `run|ticker` => values, or null when nothing is known about it
  const tried = new Map(); // `run|ticker` => when it was last asked for, so a failure is not repeated at once
  const definitions = new Map();
  let table = null, usedRun = null, openTicker = null;

  // Two share classes can look up the same stock, so an open conclusion belongs to the row's own ticker.
  const rowId = (row) => row.ticker || ticker(row);
  const run = () => runId ? runId() : "newest";
  const lookUp = (row) => found.get(`${run()}|${ticker(row)}`);
  const stockOf = (row) => ({ ...lookUp(row), ...own(row) });
  const valueOf = (definition, row) => {
    const stock = stockOf(row);
    return definition.field ? definition.field(stock) : stock[definition.key];
  };

  const columns = DEFINITIONS.filter((definition) => runColumns || !definition.run).map((definition) => {
    const renamed = !runId && ["rank", "score", "scorePercentile"].includes(definition.key);
    const key = renamed ? `run${definition.key[0].toUpperCase()}${definition.key.slice(1)}` : definition.key;
    if (existing.includes(key)) return null;
    definitions.set(key, definition);
    const sortable = !definition.link && definition.sortable !== false;
    return {
      key,
      label: renamed ? `Run ${definition.label}` : definition.label,
      defaultVisible: false,
      headerClass: "stock-extra-column",
      cellClass: definition.cellClass || "",
      ...(sortable ? { sortKey: key, sort: (row) => valueOf(definition, row), sortFirst: definition.sortFirst } : {}),
      render: (row) => {
        const symbol = ticker(row);
        if (definition.link) return symbol ? definition.link(symbol, name(row)) : "--";
        if (lookUp(row) === undefined) return "";
        const stock = stockOf(row);
        if (definition.key === "conclusion") return stock.conclusion ? conclusionButton(rowId(row), openTicker === rowId(row)) : "--";
        const cell = definition.format(valueOf(definition, row), stock, symbol, usedRun?.id);
        return renamed && usedRun ? `<span title="From run #${usedRun.id} ${escapeHtml(usedRun.name)}">${cell}</span>` : cell;
      },
    };
  }).filter(Boolean);

  async function load(wantedRun, tickers) {
    tickers.forEach((symbol) => tried.set(`${wantedRun}|${symbol}`, Date.now()));
    try {
      const response = await fetch("/api/stock-info", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tickers, ...(runId ? { runId: wantedRun } : {}) }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "Could not load the stock columns.");
      usedRun = payload.run;
      tickers.forEach((symbol) => found.set(`${wantedRun}|${symbol}`, payload.stocks[symbol] || null));
    } catch (error) {
      if (table.statusElement) table.statusElement.textContent = error.message;
      return;
    }
    if (refresh) refresh();
    else table.setRows(table.givenRows, { emptyMessage: table.emptyMessage });
  }

  // Runs after every draw: asks for whatever the showing columns still need.
  function fill(visible) {
    const needs = (key) => definitions.has(key) && !definitions.get(key).link;
    if (!needs(table.sortState?.key) && !visible.some((column) => needs(column.key))) return;
    const wantedRun = run();
    if (!wantedRun) return;
    const missing = [...new Set((allRows ? allRows() : table.givenRows).map(ticker))].filter((symbol) => {
      const id = `${wantedRun}|${symbol}`;
      return symbol && !found.has(id) && Date.now() - (tried.get(id) || 0) > 30000;
    });
    if (missing.length) load(wantedRun, missing);
  }

  return {
    columns,
    /** Does this column come from here? If so, value() gives what a row sorts by. */
    has: (key) => definitions.has(key),
    value: (row, key) => valueOf(definitions.get(key), row),
    firstDirection: (key) => definitions.get(key)?.sortFirst || "desc",
    rowDetail: (row) => {
      const conclusion = openTicker && openTicker === rowId(row) && table?.visibleColumns().some((column) => column.key === "conclusion")
        ? stockOf(row).conclusion : null;
      return conclusion ? conclusionDetail(name(row) || openTicker, conclusion) : null;
    },
    attach(dataTable) {
      table = dataTable;
      table.onRender = fill;
      table.body.addEventListener("click", (event) => {
        const button = event.target.closest("[data-conclusion-ticker]");
        if (!button) return;
        event.stopPropagation();
        openTicker = openTicker === button.dataset.conclusionTicker ? null : button.dataset.conclusionTicker;
        table.renderBody();
      });
    },
  };
}
