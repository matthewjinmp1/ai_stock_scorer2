import { DataTable, bindTablePagination } from "./data-table.js";
import { createRunCompare } from "./run-compare.js";
import { createRunIndustries } from "./run-industries.js";
import { chartLink, conclusionButton, conclusionDetail, createStockColumns, dashboardLink, priceNumber, searchLink, secLink } from "./stock-columns.js";
import { descriptionCell, escapeHtml, fetchJson, formatUsd, industryCell, mountHeader, progress, progressCounts, searchMatches, statusClass, timeAgo, watchForReload } from "./common.js";

mountHeader({ active: "runs" });

const params = new URLSearchParams(window.location.search);
const stopButton = document.querySelector("#stopButton");
const editRunButton = document.querySelector("#editRunButton");
const copyRunButton = document.querySelector("#copyRunButton");
const extendButton = document.querySelector("#extendButton");
const buildPortfolioButton = document.querySelector("#buildPortfolioButton");
const redriveFailedButton = document.querySelector("#redriveFailedButton");
const deleteButton = document.querySelector("#deleteButton");
const subagentBanner = document.querySelector("#subagentBanner");
const subagentBannerText = document.querySelector("#subagentBannerText");
const copySubagentCommandButton = document.querySelector("#copySubagentCommandButton");
const runEditor = document.querySelector("#runEditor");
const runEditorName = document.querySelector("#runEditorName");
const runEditorPrompt = document.querySelector("#runEditorPrompt");
const runEditorMaxTokens = document.querySelector("#runEditorMaxTokens");
const runEditorLowCostMode = document.querySelector("#runEditorLowCostMode");
const runEditorResponseCache = document.querySelector("#runEditorResponseCache");
const runEditorUniverse = document.querySelector("#runEditorUniverse");
const runEditorUniverseHelp = document.querySelector("#runEditorUniverseHelp");
const saveRunButton = document.querySelector("#saveRunButton");
const cancelRunEditButton = document.querySelector("#cancelRunEditButton");
const portfolioBuilder = document.querySelector("#portfolioBuilder");
const portfolioName = document.querySelector("#portfolioName");
const portfolioBaseWeighting = document.querySelector("#portfolioBaseWeighting");
const portfolioMarketCapLimit = document.querySelector("#portfolioMarketCapLimit");
const portfolioMinimumPercentile = document.querySelector("#portfolioMinimumPercentile");
const portfolioMaximumMultiplier = document.querySelector("#portfolioMaximumMultiplier");
const portfolioRuleSummary = document.querySelector("#portfolioRuleSummary");
const createPortfolioButton = document.querySelector("#createPortfolioButton");
const cancelPortfolioButton = document.querySelector("#cancelPortfolioButton");
const PORTFOLIO_PREVIEW_STORAGE_KEY = "ai-stock-scorer-portfolio-preview-v1";
const PORTFOLIO_RULES_STORAGE_KEY = "ai-stock-scorer-portfolio-rules-v1";
const runTitle = document.querySelector("#runTitle");
const runPrompt = document.querySelector("#runPrompt");
const runStatus = document.querySelector("#runStatus");
const runCount = document.querySelector("#runCount");
const runHidden = document.querySelector("#runHidden");
const statusEl = document.querySelector("#status");
const resultRows = document.querySelector("#resultRows");
const statModel = document.querySelector("#statModel");
const statProgress = document.querySelector("#statProgress");
const statQueueCount = document.querySelector("#statQueueCount");
const statEta = document.querySelector("#statEta");
const statCost = document.querySelector("#statCost");
const statTokens = document.querySelector("#statTokens");
const statTokenLimit = document.querySelector("#statTokenLimit");
const statAverageInputTokens = document.querySelector("#statAverageInputTokens");
const statAverageResponseTokens = document.querySelector("#statAverageResponseTokens");
const statAverageReasoningTokens = document.querySelector("#statAverageReasoningTokens");
const statAverageTotalTokens = document.querySelector("#statAverageTotalTokens");
const statTokenLimitRisk = document.querySelector("#statTokenLimitRisk");
const statTokenLimitRiskNote = document.querySelector("#statTokenLimitRiskNote");
const statLatency = document.querySelector("#statLatency");
const statScoreRange = document.querySelector("#statScoreRange");
const statAverageScore = document.querySelector("#statAverageScore");
const statMedianScore = document.querySelector("#statMedianScore");
const statManualCorrelation = document.querySelector("#statManualCorrelation");
const statManualCorrelationNote = document.querySelector("#statManualCorrelationNote");
const manualComparisonSelect = document.querySelector("#manualComparisonSelect");
const manualComparisonStatus = document.querySelector("#manualComparisonStatus");
const statSizeScoreCorrelation = document.querySelector("#statSizeScoreCorrelation");
const statSizeScoreCorrelationNote = document.querySelector("#statSizeScoreCorrelationNote");
const statRequests = document.querySelector("#statRequests");
const scoreTargetInput = document.querySelector("#scoreTargetInput");
const scoreDownButton = document.querySelector("#scoreDownButton");
const scoreUpButton = document.querySelector("#scoreUpButton");
const clearScoreFilterButton = document.querySelector("#clearScoreFilterButton");
const filterStatus = document.querySelector("#filterStatus");
const rankingSearchInput = document.querySelector("#rankingSearchInput");
const lastScoredInput = document.querySelector("#lastScoredInput");
const scoreFilterToolbar = document.querySelector("#scoreFilterToolbar");
const resultsTableWrap = document.querySelector("#resultsTableWrap");
const rankingTable = document.querySelector(".ranking-table");
const rankingTabCount = document.querySelector("#rankingTabCount");
const failedTabCount = document.querySelector("#failedTabCount");
const providersTabCount = document.querySelector("#providersTabCount");
const failedActions = document.querySelector("#failedActions");
const tableDisplayTools = document.querySelector(".table-display-tools");
const providersTableWrap = document.querySelector("#providersTableWrap");
const providersTableElement = document.querySelector("#providersTable");
const providerRows = document.querySelector("#providerRows");
const providerTableDisplayTools = document.querySelector("#providerTableDisplayTools");
const providerColumnSelector = document.querySelector("#providerColumnSelector");
const providerColumnSelectorOptions = document.querySelector("#providerColumnSelectorOptions");
const resetProviderColumnsButton = document.querySelector("#resetProviderColumnsButton");
const resetProviderColumnOrderButton = document.querySelector("#resetProviderColumnOrderButton");
const columnSelector = document.querySelector("#columnSelector");
const columnSelectorOptions = document.querySelector("#columnSelectorOptions");
const resetColumnsButton = document.querySelector("#resetColumnsButton");
const resetColumnOrderButton = document.querySelector("#resetColumnOrderButton");
const resultsPreviousButton = document.querySelector("#resultsPreviousButton");
const resultsNextButton = document.querySelector("#resultsNextButton");
const resultsPageStatus = document.querySelector("#resultsPageStatus");
const resultsPagination = document.querySelector("#resultsPagination");

const SORT_KEYS = new Set([
  "scoreRank",
  "score",
  "scorePercentile",
  "confidence",
  "company",
  "marketCap",
  "capRank",
  "price",
  "beta",
  "industry",
  "country",
  "model",
  "inputTokens",
  "responseTokens",
  "reasoningTokens",
  "totalTokens",
  "tokenBudgetPercent",
  "durationMs",
  "cost",
  "error",
]);
const SORT_DIRECTIONS = new Set(["asc", "desc"]);
const RESULT_VIEWS = new Set(["ranking", "marketcap", "industries", "compare", "failed", "providers", "queued", "running"]);
const LEGACY_COLUMN_STORAGE_KEY = "ai-stock-scorer-visible-run-columns-v6";
const COLUMN_STORAGE_KEYS = {
  ranking: "ai-stock-scorer-visible-ranking-columns-v1",
  failed: "ai-stock-scorer-visible-failed-columns-v1",
};
const COLUMN_ORDER_STORAGE_KEYS = {
  ranking: "ai-stock-scorer-ranking-column-order-v1",
  failed: "ai-stock-scorer-failed-column-order-v1",
};
const PROVIDER_COLUMN_STORAGE_KEY = "ai-stock-scorer-visible-provider-columns-v2";
const PROVIDER_COLUMN_ORDER_STORAGE_KEY = "ai-stock-scorer-provider-column-order-v2";

let currentRunId = params.get("id");

// The page's first requests start together (see the end of this file) instead of
// one after another; each prefetched response is used once.
const prefetched = new Map();
function prefetch(url) {
  prefetched.set(url, fetch(url, { cache: "no-store" }));
}
function startupFetch(url, options) {
  const pending = prefetched.get(url);
  if (!pending) return fetch(url, options);
  prefetched.delete(url);
  return pending;
}
let pollTimer = null;
let etaTimer = null;
let currentRun = null;
let manualRankings = [];
let initialRunEditorUniverse = "top";
let etaState = null;
const requestedSortKey = params.get("sort") === "outputTokens" ? "responseTokens" : params.get("sort");
let sortState = {
  key: SORT_KEYS.has(requestedSortKey) ? requestedSortKey : "scoreRank",
  direction: SORT_DIRECTIONS.has(params.get("dir")) ? params.get("dir") : "asc",
};
let scoreFilterTarget =
  params.has("score") && Number.isFinite(Number(params.get("score"))) ? Number(params.get("score")) : null;
// A real link (not a button calling window.open): the browser opens the tab itself, so the
// page keeps responding to the mouse when you come back, and Cmd-click works too.
let rankingSearchQuery = (params.get("q") || "").trim();
// "Latest batch only" is remembered (and synced) like other view choices; it applies to every run.
const LATEST_BATCH_KEY = "run-latest-batch-only";
let latestBatchOnly = (() => { try { return localStorage.getItem(LATEST_BATCH_KEY) === "1"; } catch (_error) { return false; } })();
// "Last scored N" is remembered the same way.
const LAST_SCORED_KEY = "run-last-scored";
const normalizeLastScored = (value) => {
  const number = Math.floor(Number(value));
  return Number.isFinite(number) && number > 0 ? number : null;
};
let lastScored = (() => { try { return normalizeLastScored(localStorage.getItem(LAST_SCORED_KEY)); } catch (_error) { return null; } })();
let matchedScore = null;
let restoredScroll = false;
let activeResultView = RESULT_VIEWS.has(params.get("tab")) ? params.get("tab") : "ranking";
let currentPage = Math.max(1, Number(params.get("page")) || 1);
let resultFilterTimer = null;
let loadSequence = 0;
function renderEmptyResults(message) {
  runResultsTable.setRows([], { emptyMessage: message });
}

function resultCompanyCell(result) {
  const logo = result.logo
    ? `<img class="logo" src="${escapeHtml(result.logo)}" alt="" loading="lazy" onerror="this.hidden=true" />`
    : "";
  return `<div class="company-cell">${logo}<div><strong class="company-name">${escapeHtml(
    result.company_name
  )}</strong><span class="ticker">${escapeHtml(result.ticker)}</span></div></div>`;
}

// The one stock whose conclusion is open below its row (opening another closes it).
let openConclusionTicker = null;

const runResultsTable = new DataTable({
  rowDetail: (result) => openConclusionTicker === result.ticker && result.conclusion
    ? conclusionDetail(result.company_name || result.ticker, result.conclusion)
    : null,
  table: rankingTable,
  body: resultRows,
  selector: columnSelector,
  selectorOptions: columnSelectorOptions,
  resetColumnsButton,
  resetOrderButton: resetColumnOrderButton,
  storageKey: (view) => COLUMN_STORAGE_KEYS[view] || LEGACY_COLUMN_STORAGE_KEY,
  orderStorageKey: (view) => COLUMN_ORDER_STORAGE_KEYS[view],
  statusElement: statusEl,
  onSort: setSort,
  loadPreferences: async (view) => {
    const response = await startupFetch(`/api/preferences/run-table-columns?view=${encodeURIComponent(view)}`);
    if (!response.ok) throw new Error("Unable to load table columns.");
    return response.json();
  },
  savePreferences: async (view, preferences) => {
    const response = await fetch(`/api/preferences/run-table-columns?view=${encodeURIComponent(view)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(preferences),
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.error || "Unable to save table columns.");
    }
  },
  columns: [
    { key: "position", label: "#", configurable: false, pinned: "start", headerClass: "position-column", cellClass: "position-cell", render: (_result, index, context) => context.offset + index + 1 },
    { key: "rank", label: "Rank", sortKey: "scoreRank", render: (result) => result.scoreRank },
    { key: "score", label: "Score", sortKey: "score", render: (result) => `<strong>${formatScore(result.score)}</strong>` },
    { key: "scorePercentile", label: "Score Percentile", sortKey: "scorePercentile", render: (result) => formatWholePercent(result.score_percentile) },
    { key: "confidence", label: "Confidence", sortKey: "confidence", render: (result) => formatScore(result.confidence_score) },
    { key: "company", label: "Company", sortKey: "company", render: resultCompanyCell },
    { key: "marketCap", label: "Market Cap", sortKey: "marketCap", render: (result) => escapeHtml(formatMarketCap(result.market_cap_value, result.market_cap)) },
    { key: "capRank", label: "Market Cap Rank", sortKey: "capRank", defaultVisible: false, render: (result) => formatNumber(result.rank) },
    { key: "price", label: "Price", sortKey: "price", defaultVisible: false, render: (result) => escapeHtml(result.price || "--") },
    { key: "beta", label: "Beta", sortKey: "beta", defaultVisible: false, render: (result) => Number.isFinite(result.beta) ? result.beta.toFixed(2) : "--" },
    { key: "industry", label: "Industry", sortKey: "industry", render: (result) => industryCell(result.industry) },
    { key: "description", label: "Description", render: (result) => descriptionCell(result.description) },
    { key: "country", label: "Country", sortKey: "country", defaultVisible: false, render: (result) => escapeHtml(result.country || "--") },
    { key: "model", label: "Model", sortKey: "model", render: (result) => result.model ? escapeHtml(result.model) : "--" },
    { key: "input", label: "Input", sortKey: "inputTokens", render: (result) => formatNumber(result.prompt_tokens) },
    { key: "response", label: "Response", sortKey: "responseTokens", render: (result) => formatNumber(result.response_tokens) },
    { key: "reasoning", label: "Reasoning", sortKey: "reasoningTokens", render: (result) => formatNumber(result.reasoning_tokens) },
    { key: "total", label: "Total Tokens", sortKey: "totalTokens", render: (result) => formatNumber(result.total_tokens) },
    { key: "budget", label: "Budget Used", sortKey: "tokenBudgetPercent", render: (result) => formatPercent(result.token_budget_used_percent) },
    { key: "time", label: "Time", sortKey: "durationMs", render: (result) => formatCompactSeconds(result.duration_ms) },
    { key: "cost", label: "Cost", sortKey: "cost", render: (result) => formatUsd(result.cost) },
    { key: "error", label: "Error", sortKey: "error", cellClass: "error-cell", available: (_context, view) => view === "failed", render: (result) => `<span>${result.error ? escapeHtml(result.error) : ""}</span>` },
    { key: "conclusion", label: "Conclusion", cellClass: "search-cell", available: (_context, view) => view === "ranking", render: (result) => result.conclusion
      ? conclusionButton(result.ticker, openConclusionTicker === result.ticker)
      : "" },
    { key: "search", label: "Search", cellClass: "search-cell", render: (result) => searchLink(result.ticker, result.company_name) },
    { key: "chart", label: "Price Chart", cellClass: "search-cell", render: (result) => chartLink(result.ticker) },
    { key: "dashboard", label: "Stock Dashboard", cellClass: "search-cell", render: (result) => dashboardLink(result.ticker) },
    { key: "sec", label: "SEC Lookup", cellClass: "search-cell", render: (result) => secLink(result.ticker) },
    { key: "actions", label: "Details", cellClass: "details-cell", render: (result) => `<button class="details-link" type="button" data-details-url="${resultUrl(result)}">Details</button>` },
    { key: "redrive", label: "Redrive", configurable: false, pinned: "end", cellClass: "failed-redrive-column table-action-cell", available: (_context, view) => view === "failed", render: (result) => `<button class="details-link row-redrive-button" type="button" data-redrive-ticker="${escapeHtml(result.ticker)}" ${currentRun?.status === "stop_requested" ? "disabled" : ""}>Redrive</button>` },
  ],
});

const providerStatsTable = new DataTable({
  table: providersTableElement,
  body: providerRows,
  selector: providerColumnSelector,
  selectorOptions: providerColumnSelectorOptions,
  resetColumnsButton: resetProviderColumnsButton,
  resetOrderButton: resetProviderColumnOrderButton,
  storageKey: PROVIDER_COLUMN_STORAGE_KEY,
  orderStorageKey: PROVIDER_COLUMN_ORDER_STORAGE_KEY,
  statusElement: statusEl,
  loadPreferences: async () => {
    const response = await startupFetch("/api/preferences/provider-table-columns");
    if (!response.ok) throw new Error("Unable to load provider table columns.");
    return response.json();
  },
  savePreferences: async (_view, preferences) => {
    const response = await fetch("/api/preferences/provider-table-columns", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(preferences),
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(payload.error || "Unable to save provider table columns.");
    }
  },
  columns: [
    { key: "provider", label: "Provider", headerClass: "provider-name-column", cellClass: "provider-name-column", sort: (row) => row.provider, render: (row) => `<span class="provider-name">${escapeHtml(row.provider)}</span>` },
    { key: "requests", label: "Requests", sort: (row) => row.request_count, render: (row) => formatNumber(row.request_count) },
    { key: "stocks", label: "Stocks", sort: (row) => row.stock_count, render: (row) => formatNumber(row.stock_count) },
    {
      key: "success",
      label: "Success",
      sort: (row) => row.success_rate_percent,
      render: (row) => `${formatNumber(row.successful_request_count)}/${formatNumber(row.request_count)} (${formatPercent(row.success_rate_percent)})`,
    },
    { key: "tokens", label: "Total Tokens", sort: (row) => row.total_tokens, render: (row) => formatNumber(row.total_tokens) },
    { key: "reasoning", label: "Reasoning Tokens", sort: (row) => row.reasoning_tokens, render: (row) => formatNumber(row.reasoning_tokens) },
    { key: "cost", label: "Cost", sort: (row) => row.cost, render: (row) => formatUsd(row.cost) },
    {
      key: "costPerMillion",
      label: "Cost / 1M Tokens",
      sort: (row) => row.cost_per_million_tokens,
      render: (row) => row.cost_per_million_tokens === null || row.cost_per_million_tokens === undefined
        ? "--"
        : `$${Number(row.cost_per_million_tokens).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`,
    },
    {
      key: "inputCostPerMillion",
      label: "Input Cost / 1M",
      sort: (row) => row.input_cost_per_million_tokens,
      render: (row) => formatCostPerMillion(row.input_cost_per_million_tokens),
    },
    {
      key: "outputCostPerMillion",
      label: "Output Cost / 1M",
      sort: (row) => row.output_cost_per_million_tokens,
      render: (row) => formatCostPerMillion(row.output_cost_per_million_tokens),
    },
    { key: "latency", label: "Avg Time", sort: (row) => row.average_latency_ms, render: (row) => formatCompactSeconds(row.average_latency_ms) },
    {
      key: "trace",
      label: "Trace Visible",
      sort: (row) => row.successful_request_count ? row.reasoning_trace_visible_percent : null,
      render: (row) => row.successful_request_count
        ? `${formatNumber(row.reasoning_trace_visible_count)}/${formatNumber(row.successful_request_count)} (${formatPercent(row.reasoning_trace_visible_percent)})`
        : "--",
    },
    { key: "cache", label: "Cache Hits", sort: (row) => row.cache_hit_count, render: (row) => formatNumber(row.cache_hit_count) },
  ],
});

// ---------- Market Cap tab: score stats for market cap ranges you pick ----------
const MARKET_CAP_RANGES_KEY = "run-market-cap-ranges";
const MARKET_CAP_SORT_KEY = "run-market-cap-sort";
const DEFAULT_MARKET_CAP_RANGES = [
  { min: 1e12, max: null },
  { min: 200e9, max: 1e12 },
  { min: 50e9, max: 200e9 },
  { min: 20e9, max: 50e9 },
  { min: 10e9, max: 20e9 },
  { min: null, max: 10e9 },
];
const marketCapForm = document.querySelector("#marketCapRangeForm");
const marketCapFromInput = document.querySelector("#marketCapFromInput");
const marketCapToInput = document.querySelector("#marketCapToInput");
const marketCapStatus = document.querySelector("#marketCapStatus");
const marketCapRowsElement = document.querySelector("#marketCapRows");
let marketCapPoints = { runId: null, count: -1, points: [] };

function readStoredJson(key) {
  try { return JSON.parse(localStorage.getItem(key)); } catch (_error) { return null; }
}

function isMarketCapBound(value) {
  return value === null || (Number.isFinite(value) && value > 0);
}

function validMarketCapRange(range) {
  return range && isMarketCapBound(range.min) && isMarketCapBound(range.max)
    && !(range.min === null && range.max === null)
    && (range.min === null || range.max === null || range.min < range.max);
}

let marketCapRanges = (() => {
  const saved = readStoredJson(MARKET_CAP_RANGES_KEY);
  return Array.isArray(saved)
    ? saved.filter(validMarketCapRange).map(({ min, max }) => ({ min, max }))
    : DEFAULT_MARKET_CAP_RANGES.map((range) => ({ ...range }));
})();

let marketCapSort = (() => {
  const saved = readStoredJson(MARKET_CAP_SORT_KEY);
  return saved && typeof saved.key === "string" && SORT_DIRECTIONS.has(saved.direction)
    ? saved
    : { key: "size", direction: "desc" };
})();

function saveMarketCapRanges() {
  try { localStorage.setItem(MARKET_CAP_RANGES_KEY, JSON.stringify(marketCapRanges)); } catch (_error) {}
}

// "10B", "$1.5T", "500m" or a plain number of billions. Empty means no limit (null).
function parseMarketCapInput(text) {
  const value = String(text || "").trim().replace(/[$,\s]/g, "");
  if (!value) return null;
  const match = value.match(/^(\d*\.?\d+)([kmbt])?$/i);
  if (!match) return NaN;
  const multiplier = { k: 1e3, m: 1e6, b: 1e9, t: 1e12 }[(match[2] || "b").toLowerCase()];
  const number = Number(match[1]) * multiplier;
  return number > 0 ? number : NaN;
}

function shortMarketCap(value) {
  const [divisor, suffix] = value >= 1e12 ? [1e12, "T"] : value >= 1e9 ? [1e9, "B"] : value >= 1e6 ? [1e6, "M"] : [1e3, "K"];
  return `$${(value / divisor).toLocaleString(undefined, { maximumFractionDigits: 2 })}${suffix}`;
}

function marketCapRangeLabel(range) {
  if (range.all) return "All stocks";
  if (range.min === null) return `Under ${shortMarketCap(range.max)}`;
  if (range.max === null) return `${shortMarketCap(range.min)}+`;
  return `${shortMarketCap(range.min)} – ${shortMarketCap(range.max)}`;
}

function marketCapRangeKey(range) {
  return `${range.min ?? ""}|${range.max ?? ""}`;
}

function medianOf(sortedValues) {
  if (!sortedValues.length) return null;
  const middle = Math.floor(sortedValues.length / 2);
  return sortedValues.length % 2 ? sortedValues[middle] : (sortedValues[middle - 1] + sortedValues[middle]) / 2;
}

function marketCapRangeRow(range, points) {
  const members = range.all ? points : points.filter((point) => {
    const cap = Number(point.market_cap);
    return cap > 0 && (range.min === null || cap >= range.min) && (range.max === null || cap < range.max);
  });
  const byNumber = (left, right) => left - right;
  const scores = members.map((point) => Number(point.score)).sort(byNumber);
  const percentiles = members.map((point) => Number(point.percentile)).filter(Number.isFinite).sort(byNumber);
  const caps = members.map((point) => Number(point.market_cap)).filter((cap) => cap > 0).sort(byNumber);
  const shareOf = (test) => percentiles.length ? (percentiles.filter(test).length / percentiles.length) * 100 : null;
  const best = members.reduce((top, point) => (
    !top || point.score > top.score || (point.score === top.score && Number(point.market_cap) > Number(top.market_cap))
      ? point : top
  ), null);
  return {
    range,
    all: Boolean(range.all),
    label: marketCapRangeLabel(range),
    count: members.length,
    share: points.length ? (members.length / points.length) * 100 : null,
    above50: shareOf((value) => value >= 50),
    top25: shareOf((value) => value >= 75),
    bottom25: shareOf((value) => value <= 25),
    medianPercentile: medianOf(percentiles),
    medianScore: medianOf(scores),
    averageScore: scores.length ? scores.reduce((sum, score) => sum + score, 0) / scores.length : null,
    minScore: scores.length ? scores[0] : null,
    maxScore: scores.length ? scores[scores.length - 1] : null,
    medianCap: medianOf(caps),
    best,
  };
}

function marketCapSortValue(row, key) {
  // Size order: by lower limit, then upper limit ("Under $10B" is the smallest).
  if (key === "size") return (row.range.min ?? 0) + (row.range.max ?? Number.MAX_SAFE_INTEGER) / 1e6;
  if (key === "best") return row.best ? Number(row.best.score) : null;
  return row[key];
}

function formatMarketCapPercent(value) {
  return value === null ? "--" : formatWholePercent(value);
}

const marketCapTable = new DataTable({
  table: document.querySelector("#marketCapTable"),
  body: marketCapRowsElement,
  selector: document.querySelector("#marketCapColumnSelector"),
  selectorOptions: document.querySelector("#marketCapColumnSelectorOptions"),
  resetColumnsButton: document.querySelector("#resetMarketCapColumnsButton"),
  resetOrderButton: document.querySelector("#resetMarketCapColumnOrderButton"),
  storageKey: "market-cap-table-columns",
  orderStorageKey: "market-cap-table-column-order",
  statusElement: marketCapStatus,
  onSort: (key) => {
    marketCapSort = marketCapSort.key === key
      ? { key, direction: marketCapSort.direction === "asc" ? "desc" : "asc" }
      : { key, direction: key === "label" ? "asc" : "desc" };
    try { localStorage.setItem(MARKET_CAP_SORT_KEY, JSON.stringify(marketCapSort)); } catch (_error) {}
    renderMarketCapView();
  },
  columns: [
    { key: "range", label: "Market Cap Range", sortKey: "size", cellClass: "market-cap-range-cell", render: (row) => escapeHtml(row.label) },
    { key: "count", label: "Stocks", sortKey: "count", render: (row) => formatNumber(row.count) },
    { key: "share", label: "% of Run", sortKey: "share", render: (row) => formatMarketCapPercent(row.share) },
    { key: "above50", label: "50th Pct+", sortKey: "above50", render: (row) => formatMarketCapPercent(row.above50) },
    { key: "top25", label: "75th Pct+", sortKey: "top25", render: (row) => formatMarketCapPercent(row.top25) },
    { key: "bottom25", label: "≤25th Pct", sortKey: "bottom25", render: (row) => formatMarketCapPercent(row.bottom25) },
    { key: "medianPercentile", label: "Median Pct", sortKey: "medianPercentile", render: (row) => formatMarketCapPercent(row.medianPercentile) },
    { key: "medianScore", label: "Median Score", sortKey: "medianScore", render: (row) => row.medianScore === null ? "--" : formatScore(row.medianScore) },
    { key: "averageScore", label: "Avg Score", sortKey: "averageScore", render: (row) => row.averageScore === null ? "--" : row.averageScore.toLocaleString(undefined, { maximumFractionDigits: 1 }) },
    { key: "scoreRange", label: "Score Range", render: (row) => row.minScore === null ? "--" : `${formatScore(row.minScore)}–${formatScore(row.maxScore)}` },
    { key: "medianCap", label: "Median Cap", sortKey: "medianCap", render: (row) => row.medianCap === null ? "--" : escapeHtml(shortMarketCap(row.medianCap)) },
    {
      key: "best",
      label: "Top Stock",
      sortKey: "best",
      render: (row) => row.best
        ? `<span title="${escapeHtml(row.best.company || "")}">${escapeHtml(row.best.ticker)}</span> <span class="muted">${escapeHtml(formatScore(row.best.score))}</span>`
        : "--",
    },
    {
      key: "remove",
      label: "Remove",
      configurable: false,
      pinned: "end",
      render: (row) => row.all
        ? ""
        : `<button class="details-link" type="button" data-remove-market-cap-range="${escapeHtml(marketCapRangeKey(row.range))}" title="Remove this range">Remove</button>`,
    },
  ],
});

function renderMarketCapView() {
  const points = marketCapPoints.points;
  const direction = marketCapSort.direction === "asc" ? 1 : -1;
  const rows = marketCapRanges
    .map((range) => marketCapRangeRow(range, points))
    .sort((left, right) => {
      const a = marketCapSortValue(left, marketCapSort.key);
      const b = marketCapSortValue(right, marketCapSort.key);
      if (a === null || a === undefined) return b === null || b === undefined ? 0 : 1;
      if (b === null || b === undefined) return -1;
      return (a < b ? -1 : a > b ? 1 : 0) * direction;
    });
  document.querySelector("#marketCapTabCount").textContent = String(marketCapRanges.length);
  marketCapTable.setSortState(marketCapSort);
  // "All stocks" stays on top as the run-wide baseline.
  marketCapTable.setRows(points.length ? [marketCapRangeRow({ all: true }, points), ...rows] : [], {
    emptyMessage: "No scored stocks in this run yet.",
  });
  const withoutCap = points.filter((point) => !(Number(point.market_cap) > 0)).length;
  marketCapStatus.textContent = `${formatNumber(points.length)} scored stocks.`
    + (withoutCap ? ` ${formatNumber(withoutCap)} have no market cap and only count in All stocks.` : "");
}

async function loadMarketCapView(run) {
  const count = run.result_page?.counts?.ranking ?? (run.results || []).length;
  if (marketCapPoints.runId === run.id && marketCapPoints.count === count) {
    renderMarketCapView();
    return;
  }
  if (marketCapPoints.runId !== run.id) marketCapTable.setLoading("Loading scores...");
  try {
    const payload = await fetchJson(`/api/runs/${encodeURIComponent(run.id)}/market-cap-points`);
    marketCapPoints = { runId: run.id, count, points: payload.points || [] };
  } catch (error) {
    marketCapStatus.textContent = error.message;
    return;
  }
  if (activeResultView === "marketcap") renderMarketCapView();
}

// Same scores as the Market Cap tab, so whichever opens first fetches them for both.
async function loadIndustryView(run) {
  const count = run.result_page?.counts?.ranking ?? (run.results || []).length;
  if (marketCapPoints.runId !== run.id || marketCapPoints.count !== count) {
    if (marketCapPoints.runId !== run.id) runIndustries.setLoading();
    try {
      const payload = await fetchJson(`/api/runs/${encodeURIComponent(run.id)}/market-cap-points`);
      marketCapPoints = { runId: run.id, count, points: payload.points || [] };
    } catch (error) {
      runIndustries.fail(error.message);
      return;
    }
  }
  if (activeResultView === "industries") runIndustries.show(marketCapPoints.points);
}

marketCapForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const min = parseMarketCapInput(marketCapFromInput.value);
  const max = parseMarketCapInput(marketCapToInput.value);
  if (Number.isNaN(min) || Number.isNaN(max)) {
    marketCapStatus.textContent = "Use amounts like 500M, 10B or 1.5T (a plain number means billions).";
    return;
  }
  if (min === null && max === null) {
    marketCapStatus.textContent = "Enter a From amount, a To amount, or both.";
    return;
  }
  if (min !== null && max !== null && min >= max) {
    marketCapStatus.textContent = "From must be lower than To.";
    return;
  }
  const range = { min, max };
  if (marketCapRanges.some((existing) => marketCapRangeKey(existing) === marketCapRangeKey(range))) {
    marketCapStatus.textContent = `${marketCapRangeLabel(range)} is already in the table.`;
    return;
  }
  marketCapRanges.push(range);
  saveMarketCapRanges();
  marketCapFromInput.value = "";
  marketCapToInput.value = "";
  renderMarketCapView();
  marketCapStatus.textContent = `Added ${marketCapRangeLabel(range)}.`;
});

document.querySelector("#defaultMarketCapRangesButton").addEventListener("click", () => {
  marketCapRanges = DEFAULT_MARKET_CAP_RANGES.map((range) => ({ ...range }));
  saveMarketCapRanges();
  renderMarketCapView();
});

marketCapRowsElement.addEventListener("click", (event) => {
  const button = event.target.closest("[data-remove-market-cap-range]");
  if (!button) return;
  marketCapRanges = marketCapRanges.filter((range) => marketCapRangeKey(range) !== button.dataset.removeMarketCapRange);
  saveMarketCapRanges();
  renderMarketCapView();
});

const runIndustries = createRunIndustries({ responseUrl, shortMarketCap });
const runCompare = createRunCompare({ responseUrl, resultCompanyCell, formatMarketCap });

// After Next/Previous, start the new page at its first row rather than where the last one ended.
function scrollToResultsTop() {
  const tabs = document.querySelector(".result-view-tabs");
  if (!tabs) return;
  const header = document.querySelector(".app-header");
  const top = tabs.getBoundingClientRect().top + window.scrollY - (header?.offsetHeight || 0) - 8;
  if (window.scrollY > top) window.scrollTo({ top: Math.max(0, top) });
}

// The table is refreshed every few seconds while scores come in, and new stocks push the others
// down. These keep the row at the top of the screen exactly where it was.
function rowsOnPage() {
  const body = ["queued", "running"].includes(activeResultView) ? document.querySelector("#queuedRows")
    : ["ranking", "failed"].includes(activeResultView) ? resultRows : null;
  return [...(body?.querySelectorAll("tr[data-ticker]") || [])];
}

function rowsOnScreen() {
  const rows = rowsOnPage();
  // Still at the top of the page (or mostly looking at what is above the table): nothing to hold.
  if (!rows.length || window.scrollY <= 0 || rows[0].getBoundingClientRect().top > window.innerHeight / 2) return [];
  const top = document.querySelector(".app-header")?.getBoundingClientRect().bottom || 0;
  return rows
    .map((row) => ({ ticker: row.dataset.ticker, top: row.getBoundingClientRect().top }))
    .filter((row) => row.top >= top && row.top < window.innerHeight);
}

function holdRowsOnScreen(before) {
  if (!before.length) return;
  const now = new Map(rowsOnPage().map((row) => [row.dataset.ticker, row]));
  const kept = before.find((row) => now.has(row.ticker));
  if (!kept) return;
  const moved = now.get(kept.ticker).getBoundingClientRect().top - kept.top;
  if (Math.abs(moved) >= 1) window.scrollBy({ top: moved, behavior: "instant" });
}

const updateResultsPagination = bindTablePagination({
  previousButton: resultsPreviousButton,
  nextButton: resultsNextButton,
  statusElement: resultsPageStatus,
  onPageChange: (page) => {
    currentPage = page;
    scrollToResultsTop();
    saveRunViewState();
    loadCurrentRun();
  },
});

function formatScore(score) {
  if (score === null || score === undefined) return "";
  return Number(score).toLocaleString(undefined, { maximumFractionDigits: 4 });
}

function formatCostPerMillion(value) {
  const number = Number(value);
  if (value === null || value === undefined || !Number.isFinite(number)) return "--";
  return `$${number.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  })}`;
}

function formatPercent(value) {
  const number = Number(value);
  if (value === null || value === undefined || !Number.isFinite(number)) return "--";
  return `${number.toLocaleString(undefined, { maximumFractionDigits: 1 })}%`;
}

function formatWholePercent(value) {
  const number = Number(value);
  if (value === null || value === undefined || !Number.isFinite(number)) return "--";
  return `${number.toLocaleString(undefined, { maximumFractionDigits: 0 })}%`;
}

function formatMarketCap(value, fallback = "") {
  const number = Number(value);
  if (!Number.isFinite(number) || number <= 0) return fallback || "--";
  const units = [
    [1e12, "T"],
    [1e9, "B"],
    [1e6, "M"],
  ];
  const [divisor, suffix] = units.find(([threshold]) => number >= threshold) || [1, ""];
  return `$ ${(number / divisor).toLocaleString(undefined, { maximumFractionDigits: 2 })}${
    suffix ? ` ${suffix}` : ""
  }`;
}

async function confirmCostEstimate({ model, reasoningMode, companyCount, actionLabel }) {
  const query = new URLSearchParams({
    model,
    reasoningMode: reasoningMode || "none",
    companyCount: String(companyCount),
  });
  const payload = await fetchJson(`/api/cost-estimate?${query.toString()}`);
  const estimate = payload.estimate;
  const sampleText = estimate.sample_size
    ? `Based on ${estimate.sample_size} recent requests.`
    : "No recent cost history; using a fallback estimate.";
  return window.confirm(
    `${actionLabel}\n\n` +
      `Stocks: ${estimate.company_count}\n` +
      `Estimated cost: ${formatUsd(estimate.estimated_cost)}\n` +
      `Average per stock: ${formatUsd(estimate.average_request_cost)}\n\n` +
      `${sampleText}\n\nContinue?`
  );
}

function formatNumber(value) {
  if (value === null || value === undefined) return "--";
  return Number(value).toLocaleString(undefined, { maximumFractionDigits: 0 });
}

function formatMs(value) {
  if (value === null || value === undefined) return "--";
  const seconds = Number(value) / 1000;
  return `${seconds.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} seconds`;
}

function formatCompactSeconds(value) {
  if (value === null || value === undefined) return "--";
  return `${(Number(value) / 1000).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}s`;
}

function formatDuration(ms) {
  if (ms === null || ms === undefined) return "--";
  const seconds = Math.max(0, Math.ceil(Number(ms) / 1000));
  if (seconds < 60) return `${seconds} sec`;
  const minutes = Math.floor(seconds / 60);
  const remainingSeconds = seconds % 60;
  if (minutes < 60) {
    return remainingSeconds ? `${minutes} min ${remainingSeconds} sec` : `${minutes} min`;
  }
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  return remainingMinutes ? `${hours} hr ${remainingMinutes} min` : `${hours} hr`;
}

function numericValue(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function runUrlWithState(scrollY = window.scrollY) {
  const url = new URL("/run.html", window.location.origin);
  if (currentRunId) url.searchParams.set("id", currentRunId);
  url.searchParams.set("sort", sortState.key);
  url.searchParams.set("dir", sortState.direction);
  url.searchParams.set("tab", activeResultView);
  if (currentPage > 1) url.searchParams.set("page", String(currentPage));
  if (scoreFilterTarget !== null) url.searchParams.set("score", String(scoreFilterTarget));
  if (rankingSearchQuery) url.searchParams.set("q", rankingSearchQuery);
  url.searchParams.set("y", String(Math.max(0, Math.round(scrollY))));
  return `${url.pathname}${url.search}`;
}

function resultUrl(result, scrollY = window.scrollY) {
  const url = new URL("/result.html", window.location.origin);
  url.searchParams.set("run", currentRunId);
  url.searchParams.set("ticker", result.ticker);
  url.searchParams.set("sort", sortState.key);
  url.searchParams.set("dir", sortState.direction);
  url.searchParams.set("tab", activeResultView);
  if (currentPage > 1) url.searchParams.set("page", String(currentPage));
  if (scoreFilterTarget !== null) url.searchParams.set("score", String(scoreFilterTarget));
  if (rankingSearchQuery) url.searchParams.set("q", rankingSearchQuery);
  url.searchParams.set("y", String(Math.max(0, Math.round(scrollY))));
  return `${url.pathname}${url.search}`;
}

function responseUrl(result, scrollY = window.scrollY) {
  const url = new URL("/response.html", window.location.origin);
  url.searchParams.set("run", currentRunId);
  url.searchParams.set("ticker", result.ticker);
  url.searchParams.set("sort", sortState.key);
  url.searchParams.set("dir", sortState.direction);
  url.searchParams.set("tab", activeResultView);
  if (currentPage > 1) url.searchParams.set("page", String(currentPage));
  if (scoreFilterTarget !== null) url.searchParams.set("score", String(scoreFilterTarget));
  if (rankingSearchQuery) url.searchParams.set("q", rankingSearchQuery);
  url.searchParams.set("y", String(Math.max(0, Math.round(scrollY))));
  return `${url.pathname}${url.search}`;
}

function saveRunViewState() {
  history.replaceState(null, "", runUrlWithState());
}

function restoreScrollPosition() {
  if (restoredScroll) return;
  restoredScroll = true;
  const y = Number(params.get("y"));
  if (!Number.isFinite(y) || y <= 0) return;

  window.scrollTo(0, y);
}

function canStop(run) {
  return run && ["queued", "running", "stop_requested"].includes(run.status);
}

function incompleteCount(run) {
  if (!run) return 0;
  if (Number.isFinite(Number(run.incomplete_count))) return Number(run.incomplete_count);
  const completedTickers = new Set(
    (run.results || [])
      .filter((result) => result.score !== null && result.score !== undefined && !result.error)
      .map((result) => result.ticker)
  );
  return Math.max(0, Number(run.company_count || 0) - completedTickers.size);
}

function etaEstimateMs(run) {
  if (!canStop(run)) return null;
  const remaining = incompleteCount(run);
  if (!remaining) return 0;
  const stats = run.stats || {};
  const averageLatencyMs = Number(stats.average_latency_ms || stats.recent_average_latency_ms || 0);
  if (!Number.isFinite(averageLatencyMs) || averageLatencyMs <= 0) return null;
  const concurrency = Math.max(1, Number(run.scoring_concurrency || 1));
  return Math.ceil(remaining / concurrency) * averageLatencyMs;
}

function updateEtaState(run) {
  if (!canStop(run)) {
    etaState = null;
    return;
  }

  const remaining = incompleteCount(run);
  const estimateMs = etaEstimateMs(run);
  const key = `${run.id}:${remaining}`;
  if (!etaState || etaState.key !== key || etaState.estimateMs !== estimateMs) {
    etaState = {
      key,
      estimateMs,
      targetAt: estimateMs === null ? null : Date.now() + estimateMs,
    };
  }
}

function renderEta(run = currentRun) {
  if (!statEta || !run) return;
  if (!canStop(run)) {
    statEta.textContent = incompleteCount(run) ? "Paused" : "Done";
    return;
  }

  if (!etaState || etaState.estimateMs === null) {
    statEta.textContent = "Calculating...";
    return;
  }

  const remainingMs = Math.max(0, etaState.targetAt - Date.now());
  statEta.textContent = formatDuration(remainingMs);
}

function startEtaTimer() {
  if (etaTimer) return;
  etaTimer = window.setInterval(() => renderEta(), 1000);
}

function numericScores(run) {
  return run.results
    .map((result) => result.score)
    .filter((score) => score !== null && score !== undefined)
    .map(Number)
    .filter((score) => Number.isFinite(score));
}

async function loadManualComparisonOptions() {
  const response = await startupFetch("/api/manual-rankings", { cache: "no-store" });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Could not load manual rankings");
  manualRankings = payload.rankings || [];
  manualComparisonSelect.innerHTML = '<option value="">No manual comparison</option>';
  for (const ranking of manualRankings) {
    const option = document.createElement("option");
    option.value = String(ranking.id);
    option.textContent = `${ranking.name} (${ranking.scored_count}/${ranking.company_count} scored)`;
    manualComparisonSelect.append(option);
  }
}

async function saveManualComparison() {
  if (!currentRun) return;
  manualComparisonSelect.disabled = true;
  manualComparisonStatus.textContent = "Updating comparison...";
  try {
    const response = await fetch(`/api/runs/${currentRun.id}/manual-ranking`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ manualRankingId: manualComparisonSelect.value || null }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not update manual comparison");
    currentRun.manual_ranking_id = payload.run.manual_ranking_id;
    currentRun.manual_comparison = payload.run.manual_comparison;
    renderRunStats(currentRun);
    manualComparisonStatus.textContent = currentRun.manual_comparison
      ? `Comparing ${currentRun.manual_comparison.sample_size} overlapping stocks.`
      : "Manual comparison cleared.";
  } catch (error) {
    manualComparisonStatus.textContent = error.message;
    manualComparisonSelect.value = currentRun.manual_ranking_id || "";
  } finally {
    manualComparisonSelect.disabled = false;
  }
}

function renderRunStats(run) {
  const stats = run.stats || {};
  const model = run.model_details || {};
  const reasoning = model.reasoning || {};
  const provider = model.provider || {};
  const scores = numericScores(run);
  const scoreStats = run.score_stats || {};
  const minScore = scoreStats.minimum ?? (scores.length ? Math.min(...scores) : null);
  const maxScore = scoreStats.maximum ?? (scores.length ? Math.max(...scores) : null);
  const averageScore = scoreStats.average ?? (scores.length
    ? scores.reduce((sum, score) => sum + score, 0) / scores.length
    : null);
  const sortedScores = [...scores].sort((left, right) => left - right);
  const middleScoreIndex = Math.floor(sortedScores.length / 2);
  const medianScore = scoreStats.median ?? (sortedScores.length
    ? sortedScores.length % 2
      ? sortedScores[middleScoreIndex]
      : (sortedScores[middleScoreIndex - 1] + sortedScores[middleScoreIndex]) / 2
    : null);

  // Subagent runs: which models actually answered; the OpenRouter settings below don't apply to them.
  if (run.is_subagent) {
    const used = run.models_used || [];
    statModel.innerHTML = `
    <span class="model-label">${escapeHtml(model.label || run.model)}</span>
    ${used.length
      ? used.map(([name, count]) => `<span class="model-id">${name ? escapeHtml(name) : "model not recorded"}: ${escapeHtml(formatNumber(count))} ${count === 1 ? "stock" : "stocks"}</span>`).join("")
      : `<span class="model-id">no stocks scored yet</span>`}
  `;
  } else statModel.innerHTML = `
    <span class="model-label">${escapeHtml(model.label || run.model)}</span>
    <span class="model-id">${escapeHtml(model.id || run.model)}</span>
    <span class="model-id">knowledge cutoff: ${escapeHtml(model.knowledge_cutoff || "Not provided")}</span>
    <span class="model-id">mode: ${escapeHtml(model.reasoning_label || run.reasoning_mode || "Non-reasoning")}</span>
    <span class="model-id">reasoning: ${escapeHtml(reasoning.effort || "none")}, exclude: ${escapeHtml(
    reasoning.exclude === undefined ? "true" : String(reasoning.exclude)
  )}</span>
    <span class="model-id">response limit: ${escapeHtml(formatNumber(run.max_tokens))} tokens</span>
    <span class="model-id">response cache: ${run.response_cache_enabled === false ? "off" : "on"} (redrives bypass)</span>
    <span class="model-id">provider routing: ${run.low_cost_mode
      ? "lowest output price, then lowest input price"
      : "all except blocked"}</span>
    <span class="model-id">blocked: ${escapeHtml((provider.ignore || []).join(", ") || "none")}</span>
  `;
  statProgress.textContent = progress(run);
  // Which group of stocks the run scores, and any confidence filter applied to it.
  const universe = run.stock_list_name
    ? `Stock list: ${run.stock_list_name}`
    : run.stock_list_id ? `Stock list #${run.stock_list_id} (deleted)` : "Top companies by market cap";
  document.querySelector("#statUniverse").textContent = universe
    + (run.minimum_confidence_score != null ? ` · confidence ≥ ${formatScore(run.minimum_confidence_score)}` : "");
  statQueueCount.textContent = formatNumber(run.queue_count || 0);
  updateEtaState(run);
  renderEta(run);
  // Subagent runs are scored by an AI assistant, so there is no API bill to show.
  statCost.textContent = run.is_subagent ? "—" : formatUsd(stats.cost);
  document.querySelector("#statWastedCost").textContent = run.is_subagent ? "—" : formatUsd(stats.wasted_cost);
  const unknownFailedCosts = Number(stats.failed_cost_unknown_count || 0);
  document.querySelector("#statWastedCostNote").textContent =
    "Failed-attempt charges, included in total cost." +
    (unknownFailedCosts ? ` Charges unknown for ${formatNumber(unknownFailedCosts)} failed attempts.` : "");

  statTokens.textContent = formatNumber(stats.total_tokens);
  document.querySelector("#statCostPerMillion").textContent = run.is_subagent
    ? "—"
    : Number(stats.total_tokens) > 0 && Number.isFinite(Number(stats.cost))
      ? formatUsd(Number(stats.cost) / Number(stats.total_tokens) * 1_000_000)
      : "--";
  statTokenLimit.textContent = formatNumber(run.max_tokens);
  statAverageInputTokens.textContent = formatNumber(stats.average_prompt_tokens);
  statAverageResponseTokens.textContent = formatNumber(stats.average_response_tokens);
  statAverageReasoningTokens.textContent = formatNumber(stats.average_reasoning_tokens);
  statAverageTotalTokens.textContent = formatNumber(stats.average_total_tokens);
  document.querySelector("#statTokensPerSecond").textContent = stats.tokens_per_second == null
    ? "--"
    : Number(stats.tokens_per_second).toLocaleString(undefined, { maximumFractionDigits: 1 });
  const riskSampleSize = Number(stats.token_limit_risk_sample_size || 0);
  const riskRate = stats.token_limit_risk_probability;
  const percent = (value) => (Number(value) * 100).toLocaleString(undefined, { maximumFractionDigits: 1 }) + "%";
  statTokenLimitRisk.textContent = riskRate == null ? "--" : percent(riskRate);
  statTokenLimitRiskNote.textContent = riskSampleSize
    ? `${formatNumber(stats.token_limit_risk_failures)} of ${formatNumber(riskSampleSize)} stocks hit the limit. ` +
      `95% uncertainty range: ${percent(stats.token_limit_risk_lower)}–${percent(stats.token_limit_risk_upper)}. ` +
      "First completed attempt per stock at this token limit; retries, cached results, and incomplete attempts excluded."
    : "No completed stocks with a recorded matching token limit yet.";
  statLatency.textContent = formatMs(stats.average_attempt_ms);
  document.querySelector("#statConnectionLatency").textContent = formatMs(stats.average_connection_ms);
  document.querySelector("#statResponseLatency").textContent = formatMs(stats.average_response_ms);
  statScoreRange.textContent =
    minScore === null ? "--" : `${formatScore(minScore)}-${formatScore(maxScore)}`;
  statAverageScore.textContent = averageScore === null ? "--" : formatScore(averageScore);
  statMedianScore.textContent = medianScore === null ? "--" : formatScore(medianScore);
  const uniqueScores = scoreStats.unique ?? new Set(scores).size;
  document.querySelector("#statUniqueScores").textContent = scores.length || scoreStats.unique
    ? `${formatNumber(uniqueScores)} of ${formatNumber(run.result_page?.counts?.ranking ?? scores.length)}`
    : "--";
  const manualComparison = run.manual_comparison;
  const manualCorrelation = Number(manualComparison?.correlation);
  statManualCorrelation.textContent = Number.isFinite(manualCorrelation)
    ? manualCorrelation.toFixed(3)
    : "--";
  statManualCorrelationNote.textContent = manualComparison
    ? `${manualComparison.name} · ${formatNumber(manualComparison.sample_size)} overlapping stocks`
    : "Select a manual ranking";
  const rawSizeScoreCorrelation = scoreStats.size_score_correlation;
  const sizeScoreCorrelation = rawSizeScoreCorrelation === null || rawSizeScoreCorrelation === undefined
    ? NaN
    : Number(rawSizeScoreCorrelation);
  const sizeScoreSampleSize = Number(scoreStats.size_score_sample_size || 0);
  statSizeScoreCorrelation.textContent = Number.isFinite(sizeScoreCorrelation)
    ? `${(sizeScoreCorrelation ** 2 * 100).toFixed(1)}%`
    : "--";
  statSizeScoreCorrelationNote.textContent = sizeScoreSampleSize >= 2
    ? `R² using log market cap · ${formatNumber(sizeScoreSampleSize)} stocks`
    : "Needs at least 2 scored stocks with market cap";
  statRequests.textContent = `${formatNumber(stats.successful_request_count || 0)} ok / ${formatNumber(
    stats.failed_request_count || 0
  )} failed`;
}

function sortValue(result, key) {
  if (key === "scoreRank") return result.scoreRank;
  if (key === "score") return numericValue(result.score);
  if (key === "scorePercentile") return numericValue(result.score_percentile);
  if (key === "confidence") return numericValue(result.confidence_score);
  if (key === "company") return `${result.company_name || ""} ${result.ticker || ""}`.toLowerCase();
  if (key === "marketCap") return numericValue(result.market_cap_value);
  if (key === "capRank") return numericValue(result.rank);
  if (key === "price") return priceNumber(result.price);
  if (key === "beta") return numericValue(result.beta);
  if (key === "industry") return (result.industry || "").toLowerCase();
  if (key === "country") return (result.country || "").toLowerCase();
  if (key === "model") return (result.model || "").toLowerCase();
  if (key === "inputTokens") return numericValue(result.prompt_tokens);
  if (key === "responseTokens") return numericValue(result.response_tokens);
  if (key === "reasoningTokens") return numericValue(result.reasoning_tokens);
  if (key === "totalTokens") return numericValue(result.total_tokens);
  if (key === "tokenBudgetPercent") return numericValue(result.token_budget_used_percent);
  if (key === "durationMs") return numericValue(result.duration_ms);
  if (key === "cost") return numericValue(result.cost);
  if (key === "error") return (result.error || "").toLowerCase();
  return result.scoreRank;
}

function compareResults(left, right, key, direction) {
  const leftValue = sortValue(left, key);
  const rightValue = sortValue(right, key);
  const leftMissing = leftValue === null || leftValue === "";
  const rightMissing = rightValue === null || rightValue === "";

  if (leftMissing && rightMissing) return left.scoreRank - right.scoreRank;
  if (leftMissing) return 1;
  if (rightMissing) return -1;

  let comparison = 0;
  if (typeof leftValue === "number" && typeof rightValue === "number") {
    comparison = leftValue - rightValue;
  } else {
    comparison = String(leftValue).localeCompare(String(rightValue), undefined, {
      numeric: true,
      sensitivity: "base",
    });
  }

  if (direction === "desc") comparison *= -1;
  return comparison || left.scoreRank - right.scoreRank;
}

function sortedResults(results) {
  return results
    .map((result, index) => ({ ...result, scoreRank: index + 1 }))
    .sort((left, right) => {
      return compareResults(left, right, sortState.key, sortState.direction);
    });
}

function scoreInFilter(result) {
  if (scoreFilterTarget === null) return true;
  if (matchedScore === null) return false;
  const score = numericValue(result.score);
  return score !== null && score === matchedScore;
}

function filteredResults(results) {
  const query = rankingSearchQuery.toLowerCase();
  return results.filter(scoreInFilter).filter((result) => {
    if (!query) return true;
    return searchMatches(query, result.company_name, result.ticker, result.industry);
  });
}

function isSuccessfulResult(result) {
  return result.score !== null && result.score !== undefined && !result.error;
}

function resultsForView(run, view = activeResultView) {
  const results = run?.results || [];
  return view === "failed"
    ? results.filter((result) => !isSuccessfulResult(result))
    : results.filter(isSuccessfulResult);
}

function updateResultViewTabs(run) {
  const counts = run.result_page?.counts;
  rankingTabCount.textContent = String(counts?.ranking ?? resultsForView(run, "ranking").length);
  failedTabCount.textContent = String(counts?.failed ?? resultsForView(run, "failed").length);
  providersTabCount.textContent = String((run.provider_stats || []).length);
  document.querySelector("#runningTabCount").textContent = String(counts?.running || 0);
  document.querySelector("#queuedTabCount").textContent = String(counts?.queued || 0);

  document.querySelectorAll("[data-result-view]").forEach((button) => {
    const isActive = button.dataset.resultView === activeResultView;
    button.classList.toggle("is-active", isActive);
    button.setAttribute("aria-selected", String(isActive));
    button.tabIndex = isActive ? 0 : -1;
  });
  scoreFilterToolbar.hidden = activeResultView !== "ranking";
  failedActions.hidden = activeResultView !== "failed";
  const showingProviders = activeResultView === "providers";
  const showingQueued = ["queued", "running"].includes(activeResultView);
  const showingMarketCap = activeResultView === "marketcap";
  const showingCompare = activeResultView === "compare";
  const showingIndustries = activeResultView === "industries";
  document.querySelector("#queuedTableWrap").hidden = !showingQueued;
  document.querySelector("#marketCapWrap").hidden = !showingMarketCap;
  document.querySelector("#compareWrap").hidden = !showingCompare;
  document.querySelector("#industriesWrap").hidden = !showingIndustries;
  document.querySelector("#marketCapTabCount").textContent = String(marketCapRanges.length);
  tableDisplayTools.hidden = showingProviders || showingQueued || showingMarketCap || showingCompare || showingIndustries;
  providerTableDisplayTools.hidden = !showingProviders;
  resultsTableWrap.hidden = showingProviders || showingQueued || showingMarketCap || showingCompare || showingIndustries;
  resultsPagination.hidden = showingProviders || showingMarketCap || showingCompare || showingIndustries;
  providersTableWrap.hidden = !showingProviders;
  rankingTable.classList.toggle("ranking-view", activeResultView === "ranking");
  rankingTable.classList.toggle("failed-view", activeResultView === "failed");
  resultsTableWrap.setAttribute(
    "aria-label",
    activeResultView === "ranking" ? "Successful stock score ranking" : "Failed stock responses"
  );
}

function setResultView(view) {
  if (!RESULT_VIEWS.has(view) || view === activeResultView) return;
  activeResultView = view;
  currentPage = 1;
  saveRunViewState();
  if (["providers", "marketcap", "industries", "compare", "queued", "running"].includes(view)) {
    if (currentRun) loadCurrentRun();
    return;
  }
  runResultsTable.setScope(view, { ...runResultsTable.context, view }).then(() => {
    if (currentRun) loadCurrentRun();
  });
}

function normalizeScoreFilterValue(value) {
  if (value === "") return null;
  const number = Number(value);
  if (!Number.isFinite(number)) return null;
  return Math.max(0, Math.min(100, number));
}

function syncScoreFilterInputs() {
  if (scoreTargetInput) scoreTargetInput.value = scoreFilterTarget === null ? "" : String(scoreFilterTarget);
}

function uniqueScores(results) {
  if (currentRun?.result_page?.score_values) return currentRun.result_page.score_values;
  return [...new Set(
    results
      .map((result) => numericValue(result.score))
      .filter((score) => score !== null)
  )].sort((left, right) => left - right);
}

function nearestScore(results, target) {
  if (target === null) return null;
  const scores = uniqueScores(results);
  if (!scores.length) return null;
  return scores.reduce((best, score) => {
    const distance = Math.abs(score - target);
    const bestDistance = Math.abs(best - target);
    if (distance < bestDistance) return score;
    if (distance === bestDistance && score > best) return score;
    return best;
  }, scores[0]);
}

function updateMatchedScore(run) {
  matchedScore = run.result_page
    ? run.result_page.matched_score
    : nearestScore(resultsForView(run, "ranking"), scoreFilterTarget);
}

function activeScoreForStepper() {
  if (matchedScore !== null) return matchedScore;
  if (scoreFilterTarget !== null) return scoreFilterTarget;
  return null;
}

function nextScoreBucket(direction) {
  const scores = uniqueScores(resultsForView(currentRun, "ranking"));
  if (!scores.length) return null;
  const activeScore = activeScoreForStepper();
  if (activeScore === null) return direction > 0 ? scores[0] : scores[scores.length - 1];
  if (direction > 0) {
    return scores.find((score) => score > activeScore) ?? null;
  }
  for (let index = scores.length - 1; index >= 0; index -= 1) {
    if (scores[index] < activeScore) return scores[index];
  }
  return null;
}

function updateScoreStepperButtons() {
  if (!scoreDownButton || !scoreUpButton) return;
  const scores = uniqueScores(resultsForView(currentRun, "ranking"));
  const activeScore = activeScoreForStepper();
  scoreDownButton.disabled = !scores.length || (activeScore !== null && !scores.some((score) => score < activeScore));
  scoreUpButton.disabled = !scores.length || (activeScore !== null && !scores.some((score) => score > activeScore));
}

function stepScoreFilter(direction) {
  const nextScore = nextScoreBucket(direction);
  if (nextScore === null) return;
  scoreFilterTarget = nextScore;
  matchedScore = nextScore;
  currentPage = 1;
  syncScoreFilterInputs();
  saveRunViewState();
  if (currentRun) loadCurrentRun();
}

function scoreFilterLabel() {
  let scoreLabel;
  if (scoreFilterTarget === null) scoreLabel = "Showing all scores.";
  else if (matchedScore === null) scoreLabel = `No completed scores available near ${scoreFilterTarget}.`;
  else if (matchedScore === scoreFilterTarget) scoreLabel = `Showing scores equal to ${matchedScore}.`;
  else scoreLabel = `Closest score to ${scoreFilterTarget} is ${matchedScore}. Showing score ${matchedScore}.`;
  const batch = currentRun?.latest_batch;
  const batchLabel = (batch?.active ? `Latest batch only (${batch.count.toLocaleString()} stocks). ` : "")
    + (currentRun?.last_scored ? `Last ${currentRun.last_scored.toLocaleString()} scored. ` : "");
  return batchLabel + (rankingSearchQuery ? `${scoreLabel} Matching "${rankingSearchQuery}".` : scoreLabel);
}

function renderLatestBatchToggle(run) {
  const batch = run.latest_batch;
  const toggle = document.querySelector("#latestBatchToggle");
  toggle.hidden = !batch || batch.batches < 2;
  document.querySelector("#latestBatchInput").checked = latestBatchOnly;
  if (toggle.hidden) return;
  const when = batch.added_at ? `, ${timeAgo(batch.added_at)}` : "";
  document.querySelector("#latestBatchInfo").textContent = `${batch.count.toLocaleString()} stocks${when}`;
}

function updateLastScored() {
  lastScored = normalizeLastScored(lastScoredInput.value);
  try {
    if (lastScored) localStorage.setItem(LAST_SCORED_KEY, String(lastScored));
    else localStorage.removeItem(LAST_SCORED_KEY);
  } catch (_error) { /* in-memory only */ }
  currentPage = 1;
  saveRunViewState();
  window.clearTimeout(resultFilterTimer);
  resultFilterTimer = window.setTimeout(loadCurrentRun, 250);
}

function setLatestBatchOnly(on) {
  latestBatchOnly = on;
  try {
    if (on) localStorage.setItem(LATEST_BATCH_KEY, "1");
    else localStorage.removeItem(LATEST_BATCH_KEY);
  } catch (_error) { /* in-memory only */ }
  currentPage = 1;
  saveRunViewState();
  if (currentRun) loadCurrentRun();
}

function updateRankingSearch() {
  rankingSearchQuery = rankingSearchInput.value.trim();
  currentPage = 1;
  saveRunViewState();
  window.clearTimeout(resultFilterTimer);
  resultFilterTimer = window.setTimeout(loadCurrentRun, 250);
}

function updateScoreFilter() {
  scoreFilterTarget = normalizeScoreFilterValue(scoreTargetInput?.value ?? "");
  currentPage = 1;
  saveRunViewState();
  window.clearTimeout(resultFilterTimer);
  resultFilterTimer = window.setTimeout(loadCurrentRun, 250);
}

function clearScoreFilter() {
  scoreFilterTarget = null;
  matchedScore = null;
  rankingSearchQuery = "";
  rankingSearchInput.value = "";
  lastScored = null;
  lastScoredInput.value = "";
  try { localStorage.removeItem(LAST_SCORED_KEY); } catch (_error) { /* in-memory only */ }
  currentPage = 1;
  syncScoreFilterInputs();
  saveRunViewState();
  if (currentRun) loadCurrentRun();
}

function updateSortHeaders() {
  runResultsTable.setSortState(sortState);
}

function setSort(key) {
  if (sortState.key === key) {
    sortState = { key, direction: sortState.direction === "asc" ? "desc" : "asc" };
  } else {
    const descendingKeys = [
      "score",
      "marketCap",
      "inputTokens",
      "responseTokens",
      "reasoningTokens",
      "durationMs",
      "cost",
    ];
    const direction = descendingKeys.includes(key)
      ? "desc"
      : "asc";
    sortState = { key, direction };
  }

  currentPage = 1;
  saveRunViewState();
  updateSortHeaders();
  if (currentRun) loadCurrentRun();
}

async function showRunEditor() {
  if (!currentRun) {
    statusEl.textContent = "Pick a saved run before editing it.";
    return;
  }
  runEditor.hidden = false;
  runEditorName.value = currentRun.name || `Run #${currentRun.id}`;
  runEditorPrompt.value = currentRun.prompt || "";
  runEditorMaxTokens.value = String(currentRun.max_tokens || 200);
  runEditorLowCostMode.checked = Boolean(currentRun.low_cost_mode);
  runEditorResponseCache.checked = currentRun.response_cache_enabled !== false;
  runEditorUniverse.disabled = true;
  runEditorUniverse.innerHTML = '<option value="">Loading universes...</option>';
  runEditorUniverseHelp.textContent =
    "Only universes containing every stock already in this run can be selected.";
  try {
    const response = await fetch(`/api/runs/${currentRun.id}/universe-options`, { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not load stock universes");
    runEditorUniverse.innerHTML = "";
    for (const optionData of payload.options || []) {
      const option = document.createElement("option");
      option.value = optionData.stock_list_id === null ? "top" : `list:${optionData.stock_list_id}`;
      option.textContent = `${optionData.name} (${optionData.company_count})${
        optionData.archived ? " — archived" : ""
      }${!optionData.eligible ? ` — missing ${optionData.missing_count} current stocks` : ""}`;
      option.disabled = !optionData.eligible && !optionData.current;
      option.selected = Boolean(optionData.current);
      runEditorUniverse.append(option);
    }
    initialRunEditorUniverse = runEditorUniverse.value;
    runEditorUniverse.disabled = false;
  } catch (error) {
    runEditorUniverse.innerHTML = '<option value="">Unavailable</option>';
    runEditorUniverseHelp.textContent = error.message;
  }
  runEditorName.focus();
}

function hideRunEditor() {
  runEditor.hidden = true;
}

// Every scored stock in the run, whatever filters (latest batch, last scored) the table has on.
function scoredStockCount() {
  const page = currentRun.result_page;
  return Number((page?.counts_all || page?.counts)?.ranking || 0);
}

function showPortfolioBuilder() {
  if (!currentRun) {
    statusEl.textContent = "Pick a saved run before building a portfolio.";
    return;
  }
  const successfulCount = scoredStockCount();
  if (!successfulCount) {
    statusEl.textContent = "This run does not have any successful scores yet.";
    return;
  }
  portfolioBuilder.hidden = false;
  portfolioName.value = `${currentRun.name || `Run #${currentRun.id}`} portfolio`;
  const saved = readStoredJson(PORTFOLIO_RULES_STORAGE_KEY) || {};
  restorePortfolioRule(portfolioBaseWeighting, saved.baseWeighting, "market_cap");
  portfolioMarketCapLimit.max = String(successfulCount);
  // Always starts at every stock in the run; the other rules are remembered.
  portfolioMarketCapLimit.value = String(successfulCount);
  restorePortfolioRule(portfolioMinimumPercentile, saved.minimumPercentile, 50);
  restorePortfolioRule(portfolioMaximumMultiplier, saved.maximumMultiplier, 4);
  updatePortfolioRuleSummary();
  portfolioName.focus();
}

function restorePortfolioRule(field, saved, fallback) {
  field.value = String(saved ?? fallback);
  if (!field.value || !field.checkValidity()) field.value = String(fallback);
}

function savePortfolioRule(name, field) {
  if (!field.value || !field.checkValidity()) return;
  const saved = readStoredJson(PORTFOLIO_RULES_STORAGE_KEY) || {};
  saved[name] = field === portfolioBaseWeighting ? field.value : Number(field.value);
  try { localStorage.setItem(PORTFOLIO_RULES_STORAGE_KEY, JSON.stringify(saved)); } catch (_error) {}
}

function updatePortfolioRuleSummary() {
  const baseDescription = {
    equal: "Eligible stocks start at equal weight.",
    sqrt_market_cap:
      "Eligible stocks start at the square root of their market cap: a company 100 times bigger starts at 10 times the weight.",
  }[portfolioBaseWeighting.value] || "Eligible stocks start at market-cap weight.";
  portfolioRuleSummary.textContent =
    `${baseDescription} The multiplier rises linearly to the maximum at the 100th score percentile.`;
}

function hidePortfolioBuilder() {
  portfolioBuilder.hidden = true;
}

async function createPortfolioFromRun() {
  if (!currentRun) return;
  const name = portfolioName.value.trim();
  const baseWeighting = portfolioBaseWeighting.value;
  const marketCapLimit = Number(portfolioMarketCapLimit.value);
  const minimumScorePercentile = Number(portfolioMinimumPercentile.value);
  const maximumMultiplier = Number(portfolioMaximumMultiplier.value);
  const successfulCount = scoredStockCount();
  if (!name) {
    statusEl.textContent = "Portfolio name is required.";
    portfolioName.focus();
    return;
  }
  if (!Number.isInteger(marketCapLimit) || marketCapLimit < 1 || marketCapLimit > successfulCount) {
    statusEl.textContent = `Choose from 1 to ${successfulCount} successfully scored companies.`;
    portfolioMarketCapLimit.focus();
    return;
  }
  if (!Number.isFinite(minimumScorePercentile) || minimumScorePercentile < 0 || minimumScorePercentile > 100) {
    statusEl.textContent = "Minimum score percentile must be from 0 to 100.";
    portfolioMinimumPercentile.focus();
    return;
  }
  if (!Number.isFinite(maximumMultiplier) || maximumMultiplier < 1 || maximumMultiplier > 100) {
    statusEl.textContent = "Maximum score multiplier must be from 1 to 100.";
    portfolioMaximumMultiplier.focus();
    return;
  }

  createPortfolioButton.disabled = true;
  statusEl.textContent = "Building portfolio...";
  try {
    const response = await fetch("/api/portfolios/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        runId: currentRun.id,
        name,
        baseWeighting,
        marketCapLimit,
        minimumScorePercentile,
        maximumMultiplier,
      }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not create portfolio");
    window.sessionStorage.setItem(
      PORTFOLIO_PREVIEW_STORAGE_KEY,
      JSON.stringify(payload.portfolio)
    );
    window.location.href = payload.url;
  } catch (error) {
    statusEl.textContent = error.message;
    createPortfolioButton.disabled = false;
  }
}

async function saveCurrentRun() {
  if (!currentRun) {
    statusEl.textContent = "Pick a saved run before editing it.";
    return;
  }

  const name = runEditorName.value.trim();
  const prompt = runEditorPrompt.value.trim();
  const maxTokens = Number(runEditorMaxTokens.value);
  const lowCostMode = runEditorLowCostMode.checked;
  const universeValue = runEditorUniverse.value;
  if (!name) {
    statusEl.textContent = "Run name is required.";
    runEditorName.focus();
    return;
  }
  if (!prompt) {
    statusEl.textContent = "Prompt is required.";
    runEditorPrompt.focus();
    return;
  }
  if (!prompt.includes("COMPANY")) {
    statusEl.textContent = "Prompt must include the COMPANY keyword.";
    runEditorPrompt.focus();
    return;
  }
  if (!Number.isInteger(maxTokens) || maxTokens < 1 || maxTokens > 32768) {
    statusEl.textContent = "Choose a response token limit from 1 to 32,768.";
    runEditorMaxTokens.focus();
    return;
  }
  if (!universeValue) {
    statusEl.textContent = "Choose an available stock universe.";
    runEditorUniverse.focus();
    return;
  }

  saveRunButton.disabled = true;
  statusEl.textContent = "Saving run...";
  try {
    const response = await fetch(`/api/runs/${currentRun.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name,
        prompt,
        maxTokens,
        lowCostMode,
        responseCacheEnabled: runEditorResponseCache.checked,
        ...(universeValue !== initialRunEditorUniverse
          ? {
              stockListId:
                universeValue === "top" ? null : Number(universeValue.replace(/^list:/, "")),
            }
          : {}),
      }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not save run");
    await loadCurrentRun();
    hideRunEditor();
    statusEl.textContent =
      "Run changes saved. Existing results were preserved; future extensions use the selected universe.";
  } catch (error) {
    statusEl.textContent = error.message;
  } finally {
    saveRunButton.disabled = false;
  }
}

async function deleteCurrentRun() {
  if (!currentRun) {
    statusEl.textContent = "Pick a saved run before archiving.";
    return;
  }

  const label = currentRun.name || `Run #${currentRun.id}`;
  deleteButton.disabled = true;
  statusEl.textContent = `Archiving ${label}...`;
  try {
    const response = await fetch(`/api/runs/${currentRun.id}`, {
      method: "DELETE",
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not archive run");
    window.location.href = "/#runs";
  } catch (error) {
    statusEl.textContent = error.message;
    deleteButton.disabled = false;
  }
}

async function extendCurrentRun() {
  if (!currentRun) {
    statusEl.textContent = "Pick a saved run before extending.";
    return;
  }
  // Counts match Progress: stocks the run hides (delisted, or foreign listings
  // labeled US) are left out here and added back when sent to the server.
  const hidden = Number(currentRun.hidden_count || 0);
  const currentCount = Math.max(0, Number(currentRun.company_count || 0) - hidden);
  const extensionLimit = Math.max(0, Number(currentRun.extension_limit || currentRun.company_count || 0) - hidden);
  if (extensionLimit <= currentCount) {
    statusEl.textContent = "This run already includes its entire stock universe.";
    return;
  }
  const nextCount = Math.min(extensionLimit, currentCount + 10);
  const value = window.prompt(
    `Extend to how many total stocks? Current total is ${currentCount}; this universe has ${extensionLimit}.`,
    String(nextCount)
  );
  if (value === null) return;

  const visibleCount = Number(value);
  if (!Number.isInteger(visibleCount)) {
    statusEl.textContent = "Enter a whole number of stocks.";
    return;
  }
  if (visibleCount <= currentCount) {
    statusEl.textContent = `Choose a stock count above ${currentCount}.`;
    return;
  }
  if (visibleCount > extensionLimit) {
    statusEl.textContent = `Choose a stock count no higher than ${extensionLimit}.`;
    return;
  }
  const companyCount = visibleCount + hidden;

  extendButton.disabled = true;
  try {
    const additionalCount = visibleCount - currentCount;
    if (!currentRun.is_subagent) {
      statusEl.textContent = "Estimating extension cost...";
      const confirmed = await confirmCostEstimate({
        model: currentRun.model,
        reasoningMode: currentRun.reasoning_mode,
        companyCount: additionalCount,
        actionLabel: `Extend this run by ${additionalCount} stocks?`,
      });
      if (!confirmed) {
        statusEl.textContent = "Extension canceled before any AI requests were sent.";
        return;
      }
    }

    statusEl.textContent = `Extending to ${visibleCount} stocks...`;
    const response = await fetch(`/api/runs/${currentRun.id}/extend`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ companyCount }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not extend run");
    await loadCurrentRun();
    if (pollTimer) window.clearTimeout(pollTimer);
    pollTimer = window.setTimeout(refreshRun, 1000);
  } catch (error) {
    statusEl.textContent = error.message;
    extendButton.disabled = !currentRun;
  }
}

function queuedProgress(progress) {
  if (progress?.phase === "queued") return { status: `Waiting to retry · ${escapeHtml(progress.last_error || "")}`, connection: "—", response: "—", activity: "—" };
  if (!progress) return { status: currentRun?.is_subagent ? "Waiting for subagent" : "Waiting / awaiting worker update", connection: "—", response: "—", activity: "—" };
  const now = Date.now() / 1000;
  const duration = (seconds) => {
    const value = Math.max(0, Math.floor(seconds));
    return value < 60 ? `${value}s` : `${Math.floor(value / 60)}m ${value % 60}s`;
  };
  const phase = { preparing: "Preparing", connecting: "Connecting", retrying: "Retrying · connecting", generating: "Generating" }[progress.phase] || "Waiting";
  const connection = progress.phase === "preparing" ? "—"
    : duration((progress.connected_at || now) - progress.started_at);
  const response = progress.connected_at ? duration(now - progress.connected_at) : "—";
  const activity = progress.last_activity_at ? `${duration(now - progress.last_activity_at)} ago` : "No response data yet";
  return { status: `${phase}${progress.attempt > 1 ? ` · attempt ${progress.attempt}` : ""}`, connection, response, activity };
}

// A queued stock has no scores yet, and the queue keeps the order it runs in.
const queueStockColumns = createStockColumns({ runColumns: false, runId: () => currentRunId, name: (row) => row.company_name });
queueStockColumns.columns.forEach((column) => { delete column.sort; delete column.sortKey; });
const queueTable = new DataTable({
  table: document.querySelector("#queuedTable"),
  body: document.querySelector("#queuedRows"),
  selector: document.querySelector("#queueColumnSelector"),
  selectorOptions: document.querySelector("#queueColumnSelectorOptions"),
  resetColumnsButton: document.querySelector("#resetQueueColumnsButton"),
  resetOrderButton: document.querySelector("#resetQueueColumnOrderButton"),
  storageKey: "queue-table-columns",
  orderStorageKey: "queue-table-column-order",
  statusElement: statusEl,
  columns: [
    { key: "position", label: "#", configurable: false, pinned: "start", render: (row) => row.position },
    { key: "company", label: "Company", render: (row) => escapeHtml(row.company_name) },
    { key: "ticker", label: "Ticker", render: (row) => escapeHtml(row.ticker) },
    { key: "status", label: "Status", render: (row) => row.live.status },
    { key: "connection", label: "Connection", render: (row) => row.live.connection },
    { key: "response", label: "Response", render: (row) => row.live.response },
    { key: "activity", label: "Last activity", render: (row) => row.live.activity },
    ...queueStockColumns.columns,
  ],
});
queueStockColumns.attach(queueTable);

async function redriveFailedStocks() {
  if (!currentRun) {
    statusEl.textContent = "Pick a saved run before redriving failed stocks.";
    return;
  }

  const failedCount = currentRun.result_page?.counts?.failed || 0;
  if (!failedCount) {
    statusEl.textContent = "This run has no failed stocks to redrive.";
    return;
  }

  redriveFailedButton.disabled = true;
  try {
    if (!currentRun.is_subagent) {
      statusEl.textContent = "Estimating redrive cost...";
      const confirmed = await confirmCostEstimate({
        model: currentRun.model,
        reasoningMode: currentRun.reasoning_mode,
        companyCount: failedCount,
        actionLabel: `Redrive all ${failedCount} failed stock${failedCount === 1 ? "" : "s"}?`,
      });
      if (!confirmed) {
        statusEl.textContent = "Redrive canceled before any AI requests were sent.";
        return;
      }
    }

    statusEl.textContent = currentRun.is_subagent
      ? `Re-queueing ${failedCount} failed stock${failedCount === 1 ? "" : "s"} for subagents...`
      : `Redriving ${failedCount} failed stock${failedCount === 1 ? "" : "s"}...`;
    const response = await fetch(`/api/runs/${currentRun.id}/redrive-failed`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not redrive failed stocks");
    await loadCurrentRun();
    if (pollTimer) window.clearTimeout(pollTimer);
    pollTimer = window.setTimeout(refreshRun, 1000);
  } catch (error) {
    statusEl.textContent = error.message;
  } finally {
    redriveFailedButton.disabled =
      !currentRun || currentRun.status === "stop_requested" || !currentRun.result_page?.counts?.failed;
  }
}

async function redriveFailedStock(ticker, button) {
  if (!currentRun || !ticker) return;

  button.disabled = true;
  try {
    if (!currentRun.is_subagent) {
      statusEl.textContent = `Estimating redrive cost for ${ticker}...`;
      const confirmed = await confirmCostEstimate({
        model: currentRun.model,
        reasoningMode: currentRun.reasoning_mode,
        companyCount: 1,
        actionLabel: `Redrive ${ticker}?`,
      });
      if (!confirmed) {
        statusEl.textContent = "Redrive canceled before any AI requests were sent.";
        return;
      }
    }

    statusEl.textContent = currentRun.is_subagent ? `Re-queueing ${ticker} for subagents...` : `Redriving ${ticker}...`;
    const response = await fetch(
      `/api/runs/${currentRun.id}/results/${encodeURIComponent(ticker)}/redrive`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      }
    );
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || `Could not redrive ${ticker}`);
    await loadCurrentRun();
    if (pollTimer) window.clearTimeout(pollTimer);
    pollTimer = window.setTimeout(refreshRun, 1000);
  } catch (error) {
    statusEl.textContent = error.message;
  } finally {
    if (button.isConnected) button.disabled = !currentRun || currentRun.status === "stop_requested";
  }
}

const promptToggle = document.querySelector("#promptToggle");
let promptExpanded = false;

function updatePromptToggle() {
  runPrompt.classList.toggle("is-clamped", !promptExpanded);
  // Measure while clamped: the toggle only appears when text is actually cut off.
  const clipped = runPrompt.scrollHeight > runPrompt.clientHeight + 2;
  promptToggle.hidden = !promptExpanded && !clipped;
  promptToggle.textContent = promptExpanded ? "Show less" : "Show full prompt";
}

promptToggle.addEventListener("click", () => {
  promptExpanded = !promptExpanded;
  updatePromptToggle();
});
window.addEventListener("resize", () => { if (!promptExpanded) updatePromptToggle(); });

function renderRun(run) {
  currentRun = run;
  manualComparisonSelect.value = run.manual_ranking_id ? String(run.manual_ranking_id) : "";
  manualComparisonStatus.textContent = run.manual_comparison
    ? `Comparing ${run.manual_comparison.sample_size} overlapping stocks.`
    : "";
  runTitle.textContent = run.name || `Run #${run.id}`;
  runPrompt.textContent = run.prompt;
  runStatus.textContent = String(run.status || "").replaceAll("_", " ");
  runStatus.className = statusClass(run.status);
  runStatus.title = `${progress(run)} stocks done`;
  if (runPrompt.dataset.prompt !== run.prompt) {
    runPrompt.dataset.prompt = run.prompt;
    updatePromptToggle();
  }
  const page = run.result_page || {
    page: 1,
    total_pages: 1,
    total: run.results.length,
    offset: 0,
    counts: {
      ranking: resultsForView(run, "ranking").length,
      failed: resultsForView(run, "failed").length,
    },
  };
  currentPage = page.page;
  const runCounts = page.counts_all || page.counts;
  runCount.textContent = String((runCounts?.ranking || 0) + (runCounts?.failed || 0));
  renderLatestBatchToggle(run);
  const hiddenTickers = run.hidden_tickers || [];
  runHidden.hidden = !hiddenTickers.length;
  runHidden.textContent = `${hiddenTickers.length} hidden: ${hiddenTickers.join(", ")}`;
  const hiddenReasons = run.hidden_reasons || {};
  runHidden.title = "Not a current US exchange listing, so left out of rankings, stats and portfolios:\n"
    + hiddenTickers.map((ticker) => `${ticker}: ${hiddenReasons[ticker] || "no longer listed"}`).join("\n");
  updateResultsPagination({ page: page.page, totalPages: page.total_pages });
  statusEl.textContent = run.error || "";
  renderRunStats(run);
  updateMatchedScore(run);
  updateResultViewTabs(run);
  const showSubagentBanner = Boolean(run.is_subagent && run.status === "waiting");
  if (subagentBanner) {
    subagentBanner.hidden = !showSubagentBanner;
    if (showSubagentBanner) {
      const remaining = Math.max(0, progressCounts(run).total - ((runCounts?.ranking || 0) + (runCounts?.failed || 0)));
      subagentBannerText.textContent = `${remaining.toLocaleString()} of ${progressCounts(run).total.toLocaleString()} stocks left to score. Nothing runs until you tell your AI assistant: "fill in stock scorer run #${run.id}".`;
    }
  }
  stopButton.disabled = !canStop(run);
  stopButton.textContent = run.status === "stop_requested" ? "Stopping..." : "Stop";
  editRunButton.disabled = false;
  copyRunButton.disabled = false;
  extendButton.disabled = canStop(run) || Number(run.extension_limit || 0) <= Number(run.company_count || 0);
  buildPortfolioButton.disabled = canStop(run) || !(runCounts?.ranking || 0);
  redriveFailedButton.disabled = run.status === "stop_requested" || !(runCounts?.failed || 0);
  deleteButton.disabled = false;

  if (["queued", "running"].includes(activeResultView)) {
    queueTable.context = { rowAttributes: (row) => `data-ticker="${escapeHtml(row.ticker)}"` };
    queueTable.setRows(run.results.map((row, index) => ({ ...row, position: page.offset + index + 1, live: queuedProgress(row.progress) })), {
      emptyMessage: `No stocks ${activeResultView}.`,
    });
    restoreScrollPosition();
    return;
  }
  if (activeResultView === "compare") {
    runCompare.load(run).then(restoreScrollPosition);
    return;
  }
  if (activeResultView === "industries") {
    loadIndustryView(run).then(restoreScrollPosition);
    return;
  }
  if (activeResultView === "marketcap") {
    loadMarketCapView(run);
    restoreScrollPosition();
    return;
  }
  if (activeResultView === "providers") {
    providerStatsTable.setRows(run.provider_stats || [], {
      emptyMessage: "No provider information has been recorded for this run yet.",
    });
    restoreScrollPosition();
    return;
  }

  if (!run.results.length) {
    const hasAnyResults = (page.counts?.ranking || 0) + (page.counts?.failed || 0) > 0;
    const emptyMessage = hasAnyResults
      ? activeResultView === "failed"
        ? "No failed responses in this run."
        : "No scores match this filter."
      : run.is_subagent && run.status === "waiting"
        ? "Waiting for subagents to fill in scores..."
        : "Waiting for scores...";
    renderEmptyResults(emptyMessage);
    filterStatus.textContent = `${scoreFilterLabel()} ${page.total.toLocaleString()} rows match.`;
    updateScoreStepperButtons();
    return;
  }

  updateSortHeaders();
  const visibleResults = run.result_page ? run.results : sortedResults(
    activeResultView === "ranking" ? filteredResults(resultsForView(run)) : resultsForView(run)
  );
  filterStatus.textContent = `${scoreFilterLabel()} ${page.total.toLocaleString()} rows match. Page ${page.page.toLocaleString()} of ${page.total_pages.toLocaleString()}.`;
  updateScoreStepperButtons();
  if (!visibleResults.length) {
    const emptyMessage =
      activeResultView === "failed"
        ? "No failed responses in this run."
        : page.counts?.ranking
          ? "No scores match this filter."
          : "No successful scores yet.";
    renderEmptyResults(emptyMessage);
    restoreScrollPosition();
    return;
  }
  runResultsTable.setContext({
    offset: page.offset,
    view: activeResultView,
    rowAttributes: (result) => `data-ticker="${escapeHtml(result.ticker)}"`,
  });
  runResultsTable.setRows(visibleResults);
  restoreScrollPosition();
}

function refreshRun() {
  return loadCurrentRun({ holdSpot: true });
}

async function loadCurrentRun({ holdSpot = false } = {}) {
  if (!currentRunId) {
    currentRun = null;
    editRunButton.disabled = true;
    copyRunButton.disabled = true;
    extendButton.disabled = true;
    buildPortfolioButton.disabled = true;
    redriveFailedButton.disabled = true;
    deleteButton.disabled = true;
    stopButton.disabled = true;
    statusEl.textContent = "No saved runs yet.";
    renderEmptyResults("Create a scoring run first.");
    return;
  }

  // One refresh loop: a pending timed refresh is replaced by this load.
  if (pollTimer) {
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
  const sequence = ++loadSequence;
  const response = await startupFetch(currentRunUrl(holdSpot ? rowsOnScreen()[0]?.ticker : ""), { cache: "no-store" });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Could not load run");
  if (sequence !== loadSequence) return;
  const before = holdSpot ? rowsOnScreen() : [];
  renderRun(payload.run);
  holdRowsOnScreen(before);

  if (payload.run.status === "queued" || payload.run.status === "running" || payload.run.status === "stop_requested") {
    pollTimer = window.setTimeout(refreshRun, 2500);
  } else if (payload.run.status === "waiting" && payload.run.is_subagent) {
    pollTimer = window.setTimeout(refreshRun, 4000);
  }
}

function currentRunUrl(near = "") {
  const query = new URLSearchParams({
    page: String(currentPage),
    pageSize: "100",
    view: ["queued", "running"].includes(activeResultView) ? activeResultView : activeResultView === "failed" ? "failed" : "ranking",
    sort: sortState.key,
    dir: sortState.direction,
  });
  if (activeResultView === "ranking" && scoreFilterTarget !== null) {
    query.set("score", String(scoreFilterTarget));
  }
  if (activeResultView === "ranking" && rankingSearchQuery) query.set("q", rankingSearchQuery);
  if (latestBatchOnly) query.set("batch", "latest");
  if (lastScored) query.set("last", String(lastScored));
  if (near) query.set("near", near);
  return `/api/runs/${currentRunId}?${query.toString()}`;
}

function copyCurrentRun() {
  if (!currentRun) {
    statusEl.textContent = "Pick a saved run before copying its settings.";
    return;
  }
  window.location.href = `/?editRun=${encodeURIComponent(currentRun.id)}`;
}

async function stopCurrentRun() {
  if (!currentRunId || !currentRun) {
    statusEl.textContent = "Pick a running run before stopping.";
    return;
  }

  stopButton.disabled = true;
  stopButton.textContent = "Stopping...";
  statusEl.textContent = "Stop requested. The current company request may finish first.";

  try {
    const response = await fetch(`/api/runs/${currentRunId}/stop`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not stop run");
    renderRun({ ...payload.run, results: currentRun.results });
    if (pollTimer) window.clearTimeout(pollTimer);
    pollTimer = window.setTimeout(refreshRun, 1000);
  } catch (error) {
    statusEl.textContent = error.message;
    stopButton.disabled = !canStop(currentRun);
    stopButton.textContent = "Stop";
  }
}

stopButton.addEventListener("click", stopCurrentRun);
copySubagentCommandButton?.addEventListener("click", async () => {
  if (!currentRun) return;
  const text = `Fill in stock scorer run #${currentRun.id} with subagents`;
  try {
    await navigator.clipboard.writeText(text);
    statusEl.textContent = `Copied: "${text}"`;
  } catch {
    statusEl.textContent = `Tell your AI assistant: "${text}"`;
  }
});
manualComparisonSelect.addEventListener("change", saveManualComparison);
editRunButton.addEventListener("click", showRunEditor);
copyRunButton.addEventListener("click", copyCurrentRun);
extendButton.addEventListener("click", extendCurrentRun);
buildPortfolioButton.addEventListener("click", showPortfolioBuilder);
portfolioBaseWeighting.addEventListener("change", updatePortfolioRuleSummary);
Object.entries({
  baseWeighting: portfolioBaseWeighting,
  minimumPercentile: portfolioMinimumPercentile,
  maximumMultiplier: portfolioMaximumMultiplier,
}).forEach(([name, field]) => field.addEventListener("change", () => savePortfolioRule(name, field)));
createPortfolioButton.addEventListener("click", createPortfolioFromRun);
cancelPortfolioButton.addEventListener("click", hidePortfolioBuilder);
redriveFailedButton.addEventListener("click", redriveFailedStocks);
saveRunButton.addEventListener("click", saveCurrentRun);
cancelRunEditButton.addEventListener("click", hideRunEditor);
deleteButton.addEventListener("click", deleteCurrentRun);
scoreTargetInput.addEventListener("input", updateScoreFilter);
rankingSearchInput.addEventListener("input", updateRankingSearch);
lastScoredInput.addEventListener("input", updateLastScored);
scoreDownButton.addEventListener("click", () => stepScoreFilter(-1));
scoreUpButton.addEventListener("click", () => stepScoreFilter(1));
clearScoreFilterButton.addEventListener("click", clearScoreFilter);
document.querySelector("#latestBatchInput").addEventListener("change", (event) => setLatestBatchOnly(event.target.checked));
document.querySelectorAll("[data-result-view]").forEach((button) => {
  button.addEventListener("click", () => setResultView(button.dataset.resultView));
});
resultRows.addEventListener("click", (event) => {
  // Search, Chart and Dashboard are plain links that open a new tab; leave them to the browser.
  if (event.target.closest("[data-external-link]")) return;
  const conclusionButton = event.target.closest("[data-conclusion-ticker]");
  if (conclusionButton) {
    event.preventDefault();
    event.stopPropagation();
    const ticker = conclusionButton.dataset.conclusionTicker;
    openConclusionTicker = openConclusionTicker === ticker ? null : ticker;
    runResultsTable.renderBody();
    return;
  }
  const redriveButton = event.target.closest("[data-redrive-ticker]");
  if (redriveButton) {
    event.preventDefault();
    event.stopPropagation();
    redriveFailedStock(redriveButton.dataset.redriveTicker, redriveButton);
    return;
  }
  // Only the Details button opens a stock; clicking the row itself does nothing.
  const detailsButton = event.target.closest("[data-details-url]");
  if (!detailsButton) return;
  const destination = new URL(detailsButton.dataset.detailsUrl, window.location.origin);
  destination.searchParams.set("sort", sortState.key);
  destination.searchParams.set("dir", sortState.direction);
  destination.searchParams.set("y", String(Math.max(0, Math.round(window.scrollY))));
  event.preventDefault();
  saveRunViewState();
  window.location.href = `${destination.pathname}${destination.search}`;
});

watchForReload();

[
  "/api/preferences/run-table-columns?view=ranking",
  "/api/preferences/run-table-columns?view=failed",
  "/api/preferences/provider-table-columns",
  "/api/manual-rankings",
].forEach(prefetch);
if (currentRunId) prefetch(currentRunUrl());

try {
  await runResultsTable.initialize("ranking", { view: "ranking", offset: 0 });
  await runResultsTable.initialize("failed", { view: "failed", offset: 0 });
  await providerStatsTable.initialize("providers");
  await runCompare.initialize();
  await runIndustries.initialize();
  await marketCapTable.initialize("default", { rowClass: (row) => (row.all ? "market-cap-all-row" : "") });
  if (activeResultView === "ranking" || activeResultView === "failed") {
    await runResultsTable.setScope(activeResultView, { view: activeResultView, offset: 0 });
  }
  syncScoreFilterInputs();
  rankingSearchInput.value = rankingSearchQuery;
  lastScoredInput.value = lastScored ? String(lastScored) : "";
  startEtaTimer();
  await loadManualComparisonOptions();
  await loadCurrentRun();
} catch (error) {
  statusEl.textContent = error.message;
}
