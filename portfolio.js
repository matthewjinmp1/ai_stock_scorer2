import { DataTable } from "./data-table.js";
import { createStockColumns } from "./stock-columns.js";
import { marketCapRanges } from "./market-cap-ranges.js";
import { mountFinancials } from "./portfolio-financials.js";
import { mountPortfolioIndustries } from "./portfolio-industries.js";
import { escapeHtml, mountHeader } from "./common.js";
import { draftOrders, allocateOrders, allocateBuysOverPositions, limitPriceFor, LIMIT_BUFFER_PERCENT } from "./ibkr-export.mjs";

mountHeader({ active: "runs" });

let exportPortfolio;
let exportOrders = [];
let savingBasket = false;
let basketSchedule = null;
const ibkrRows = document.querySelector("#ibkrOrders");
const ibkrStatus = document.querySelector("#ibkrStatus");
const saveIbkrButton = document.querySelector("#saveIbkr");

// The tab last looked at: the holdings, how they spread across market cap ranges or industries, or their combined financials.
const PORTFOLIO_TAB_KEY = "ai-stock-scorer-portfolio-tab";
const portfolioTabs = [...document.querySelectorAll("[data-portfolio-tab]")];
const savedPortfolioTab = localStorage.getItem(PORTFOLIO_TAB_KEY);
let portfolioTab = portfolioTabs.some((tab) => tab.dataset.portfolioTab === savedPortfolioTab) ? savedPortfolioTab : "holdings";
const financials = mountFinancials();
const industries = mountPortfolioIndustries({ shareBar });
portfolioTabs.forEach((tab) => tab.addEventListener("click", () => {
  portfolioTab = tab.dataset.portfolioTab;
  localStorage.setItem(PORTFOLIO_TAB_KEY, portfolioTab);
  showPortfolioView();
}));

function showPortfolioView() {
  const exporting = Boolean(exportPortfolio) && window.location.hash === "#ibkr";
  document.querySelectorAll("[data-portfolio-view]").forEach(element => {
    const tab = element.dataset.portfolioView; // empty: shown with either tab
    element.hidden = exporting || Boolean(tab && tab !== portfolioTab);
  });
  portfolioTabs.forEach((tab) => {
    const active = tab.dataset.portfolioTab === portfolioTab;
    tab.classList.toggle("is-active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  document.querySelector("#ibkrExport").hidden = !exporting;
  if (!exporting && portfolioTab === "financials") financials.show();
  if (!exporting && portfolioTab === "industries") industries.show();
  if (exportPortfolio) document.title = `${exportPortfolio.name} - ${exporting ? "Export to IBKR" : "Portfolio"}`;
}

document.querySelector("#openIbkrExport").addEventListener("click", () => {
  window.location.hash = "ibkr";
});
document.querySelector("#backToPortfolio").addEventListener("click", () => {
  window.location.hash = "";
});
window.addEventListener("hashchange", () => {
  showPortfolioView();
  const target = window.location.hash === "#ibkr" ? "#ibkrExportTitle" : "#openIbkrExport";
  document.querySelector(target).focus();
  window.scrollTo({ top: 0 });
});

const formatUsd = cents => (cents / 100).toLocaleString("en-US", {style: "currency", currency: "USD"});
const positionCell = (shares, cents) => shares == null ? "—" : `<strong>${cents == null ? "—" : formatUsd(cents)}</strong><span class="ticker">${formatNumber(shares, 4)} shares</span>`;
const ibkrStockColumns = createStockColumns({
  existing: ["score", "scorePercentile"],
  ticker: (row) => row.holding.ticker,
  name: (row) => row.holding.company_name,
  own: (row) => ({ price: row.holding.price, marketCap: row.holding.market_cap_value }),
  runId: () => exportPortfolio?.run_id,
});
const targetCents = row => row.currentCents == null || row.buyCents == null ? null : row.currentCents + row.buyCents;
const ibkrTable = new DataTable({
  table: document.querySelector(".ibkr-table"),
  body: ibkrRows,
  selector: document.querySelector("#ibkrColumnSelector"),
  selectorOptions: document.querySelector("#ibkrColumnSelectorOptions"),
  resetColumnsButton: document.querySelector("#resetIbkrColumnsButton"),
  resetOrderButton: document.querySelector("#resetIbkrColumnOrderButton"),
  storageKey: "ibkr-table-columns",
  orderStorageKey: "ibkr-table-column-order",
  defaultSort: { key: "position", direction: "asc" },
  rowDetail: ibkrStockColumns.rowDetail,
  statusElement: ibkrStatus,
  columns: [
    { key: "position", label: "#", configurable: false, pinned: "start", sort: (row) => row.index, sortFirst: "asc", render: (row) => row.index + 1 },
    { key: "company", label: "Company", sort: ({holding}) => holding.company_name || holding.ticker, render: ({holding, order}) => {
      const logo = holding.logo ? `<img class="logo" src="${escapeHtml(holding.logo)}" alt="" loading="lazy" onerror="this.hidden=true" />` : "";
      return `<div class="company-cell">${logo}<div><strong class="company-name">${escapeHtml(holding.company_name || holding.ticker)}</strong><span class="ticker">${escapeHtml(order.symbol)}</span>${!order.supported ? '<span class="ticker">Non-US: excluded</span>' : ""}</div></div>`;
    } },
    { key: "score", label: "Score", sort: ({holding}) => holding.score, render: ({holding}) => `<strong>${formatNumber(holding.score)}</strong>` },
    { key: "scorePercentile", label: "Score percentile", sort: ({holding}) => holding.score_percentile, render: ({holding}) => `${formatNumber(holding.score_percentile, 1)}%` },
    { key: "weight", label: "Target weight", sort: ({order}) => order.weight, render: ({order}) => `${formatNumber(order.weight, 4)}%` },
    { key: "current", label: "Current position", sort: (row) => row.currentCents, render: (row) => positionCell(row.current, row.currentCents) },
    { key: "buy", label: "+ Buy amount", sort: (row) => row.buyCents, render: (row) => positionCell(row.buy, row.buyCents) },
    { key: "target", label: "= Target position", sort: targetCents, render: (row) => positionCell(row.current == null ? null : row.current + row.buy, targetCents(row)) },
    { key: "limitPrice", label: "Limit price (USD)", sort: ({price, priced}) => priced ? price : null, render: ({price, priced}) => priced ? `<strong>${formatUsd(Math.round(limitPriceFor(price) * 100))}</strong><span class="ticker">fetched ${formatUsd(Math.round(price * 100))}</span>` : "—" },
    ...ibkrStockColumns.columns,
  ],
});
ibkrStockColumns.attach(ibkrTable);

function renderIbkrOrders() {
  ibkrTable.setRows(exportOrders.map((order, index) => {
    const price = Number(order.limitPrice);
    const priced = order.limitPrice !== "" && Number.isFinite(price) && price > 0;
    const current = order.currentQuantity;
    const buy = order.included ? Number(order.quantity) : 0;
    return {
      index, order, holding: exportPortfolio.holdings[index], price, priced, current, buy,
      currentCents: current == null || !priced ? null : Math.round(current * price * 100),
      buyCents: priced ? Math.round(buy * price * 100) : null,
    };
  }), { emptyMessage: "No holdings." });
  updateIbkrSummary();
}

function reviewedIbkrOrders() {
  const selected = exportOrders.filter(order => order.included);
  for (const order of selected) {
    if (!Number.isFinite(Number(order.quantity)) || Math.abs(Number(order.quantity) * 10000 - Math.round(Number(order.quantity) * 10000)) > 1e-6 || Number(order.quantity) < 0 || Number(order.quantity) > 1e9) throw new Error(`${order.symbol}: enter a nonnegative share quantity with at most four decimal places.`);
  }
  return selected.filter(order => Number(order.quantity) > 0).map(order => {
    const price = Number(order.limitPrice);
    if (!Number.isFinite(price) || price < 0.01 || price > 1e9 || Math.abs(price * 100 - Math.round(price * 100)) > 1e-6) throw new Error(`${order.symbol}: fetch a valid source price before saving.`);
    return { symbol: order.symbol, sourceSymbol: order.sourceSymbol, quantity: Number(order.quantity), limitPrice: price.toFixed(2) };
  });
}

function updateIbkrSummary() {
  const summary = document.querySelector("#ibkrSummary");
  try {
    const orders = reviewedIbkrOrders();
    const total = orders.reduce((sum, order) => sum + order.quantity * limitPriceFor(order.limitPrice), 0);
    const budget = Number(document.querySelector("#ibkrBudget").value);
    const remaining = budget > 0 ? ` ${total > budget ? "Over budget by" : "Unallocated budget:"} $${formatNumber(Math.abs(budget - total))}.` : "";
    const omitted = exportOrders.length - orders.length;
    summary.textContent = `${orders.length} ${orders.length === 1 ? "order" : "orders"} · $${formatNumber(total)} maximum at limit prices.${remaining} ${omitted} ${omitted === 1 ? "holding" : "holdings"} omitted (excluded or zero shares).`;
    saveIbkrButton.disabled = savingBasket || !orders.length || !basketSchedule;
  } catch (error) {
    summary.textContent = error.message;
    saveIbkrButton.disabled = true;
  }
}

document.querySelector("#allCashIbkr").addEventListener("click", async () => {
  if (savingBasket) return;
  savingBasket = true;
  const button = document.querySelector("#allCashIbkr");
  button.disabled = true;
  document.querySelector("#calculateIbkr").disabled = true;
  updateIbkrSummary();
  ibkrStatus.textContent = "Reading available cash from IBKR…";
  try {
    const response = await fetch("/api/portfolios/ibkr-cash", {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Unable to read cash.");
    document.querySelector("#ibkrBudget").value = result.cash;
    exportOrders = exportOrders.map(order => ({...order, quantity: 0}));
    const asOf = result.asOf ? ` (Flex report as of ${result.asOf.replace(/(\d{4})(\d{2})(\d{2})/, "$1-$2-$3")}; newer deposits and pending orders are not included)` : "";
    ibkrStatus.textContent = `Budget set to $${result.cash}${asOf}. Fetch prices and calculate shares next.`;
  } catch (error) { ibkrStatus.textContent = error.message; }
  finally {
    savingBasket = false;
    button.disabled = false;
    document.querySelector("#calculateIbkr").disabled = false;
    renderIbkrOrders();
  }
});
function invalidateIbkrSizing() {
  basketSchedule = null;
  exportOrders = exportOrders.map(order => ({...order, quantity: 0, currentQuantity: undefined}));
  renderIbkrOrders();
}
document.querySelector("#ibkrBudget").addEventListener("input", invalidateIbkrSizing);
document.querySelector("#balanceIbkr").addEventListener("change", invalidateIbkrSizing);
document.querySelector("#calculateIbkr").addEventListener("click", async () => {
  if (savingBasket) return;
  const button = document.querySelector("#calculateIbkr");
  button.disabled = true;
  const balance = document.querySelector("#balanceIbkr").checked;
  const budget = Number(document.querySelector("#ibkrBudget").value);
  document.querySelector("#balanceIbkr").disabled = true;
  document.querySelector("#ibkrBudget").disabled = true;
  savingBasket = true;
  basketSchedule = null;
  exportOrders = exportOrders.map(order => ({ ...order, limitPrice: "", quantity: 0, currentQuantity: undefined }));
  renderIbkrOrders();
  ibkrStatus.textContent = "Fetching US prices from CompaniesMarketCap…";
  try {
    const scheduleResponse = await fetch("/api/portfolios/ibkr-schedule");
    const schedule = await scheduleResponse.json();
    if (!scheduleResponse.ok) throw new Error(schedule.error || "Unable to determine trading date.");
    const response = await fetch("/api/portfolios/ibkr-prices", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({symbols: exportOrders.filter(order => order.included).map(order => order.sourceSymbol)}),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Price fetch failed.");
    exportOrders = exportOrders.map(order => ({...order, limitPrice: result.prices[order.sourceSymbol] || ""}));
    if (balance) {
      ibkrStatus.textContent = "Reading current positions from IBKR…";
      const positionsResponse = await fetch("/api/portfolios/ibkr-positions", {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"});
      const snapshot = await positionsResponse.json();
      if (!positionsResponse.ok) throw new Error(snapshot.error || "Unable to read positions.");
      exportOrders = allocateBuysOverPositions(exportOrders, budget, snapshot.positions);
    } else {
      exportOrders = allocateOrders(exportOrders, budget);
    }
    basketSchedule = schedule;
    document.querySelector("#ibkrSchedule").textContent = `Limit orders (${LIMIT_BUFFER_PERCENT}% above fetched prices) activate ${schedule.label}. Submit in TWS before that time. This is a one-time basket.`;
    ibkrStatus.textContent = `Prices fetched ${new Date(result.fetchedAt * 1000).toLocaleString()}. Source prices may be delayed.`;
  } catch (error) { ibkrStatus.textContent = error.message; }
  finally { savingBasket = false; button.disabled = false; document.querySelector("#balanceIbkr").disabled = false; document.querySelector("#ibkrBudget").disabled = false; renderIbkrOrders(); }
});
saveIbkrButton.addEventListener("click", async () => {
  if (savingBasket) return;
  savingBasket = true;
  document.querySelector("#calculateIbkr").disabled = true;
  saveIbkrButton.disabled = true;
  ibkrStatus.textContent = "Rechecking fresh US prices and saving CSV…";
  try {
    const response = await fetch("/api/portfolios/export-ibkr", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: exportPortfolio.name, orders: reviewedIbkrOrders(), scheduledAt: basketSchedule?.scheduledAt }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not save IBKR CSV.");
    ibkrStatus.textContent = `Saved ${result.orderCount} ${result.orderCount === 1 ? "order" : "orders"}. IBKR Lite: in Risk Navigator, choose Portfolio → Import, select ${result.riskNavigatorPath}, select every row, right-click, and choose Add Portfolio. IBKR Pro: load ${result.path} in BasketTrader (scheduled for ${result.label}). Review the orders before transmitting.`;
  } catch (error) { ibkrStatus.textContent = error.message; }
  finally { savingBasket = false; document.querySelector("#calculateIbkr").disabled = false; renderIbkrOrders(); }
});

const PORTFOLIO_PREVIEW_STORAGE_KEY = "ai-stock-scorer-portfolio-preview-v1";
const statusEl = document.querySelector("#portfolioStatus");
const rowsEl = document.querySelector("#portfolioRows");
const backToRunButton = document.querySelector("#backToRunButton");
const columnSelector = document.querySelector("#portfolioColumnSelector");
const columnSelectorOptions = document.querySelector("#portfolioColumnSelectorOptions");
const resetColumnsButton = document.querySelector("#resetPortfolioColumnsButton");
const resetColumnOrderButton = document.querySelector("#resetPortfolioColumnOrderButton");
const PORTFOLIO_COLUMN_STORAGE_KEY = "ai-stock-scorer-visible-portfolio-columns-v1";
const PORTFOLIO_COLUMN_ORDER_STORAGE_KEY = "ai-stock-scorer-portfolio-column-order-v1";

function formatNumber(value, maximumFractionDigits = 2) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "--";
  return number.toLocaleString(undefined, { maximumFractionDigits });
}

function formatMarketCap(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "--";
  if (number >= 1e12) return `$ ${formatNumber(number / 1e12)} T`;
  if (number >= 1e9) return `$ ${formatNumber(number / 1e9)} B`;
  if (number >= 1e6) return `$ ${formatNumber(number / 1e6)} M`;
  return `$ ${formatNumber(number, 0)}`;
}

const portfolioStockColumns = createStockColumns({
  existing: ["score", "scorePercentile", "marketCap"],
  name: (holding) => holding.company_name,
  own: (holding) => ({ price: holding.price }),
  runId: () => exportPortfolio?.run_id,
});

const portfolioTable = new DataTable({
  table: document.querySelector(".portfolio-table"),
  body: rowsEl,
  selector: columnSelector,
  selectorOptions: columnSelectorOptions,
  resetColumnsButton,
  resetOrderButton: resetColumnOrderButton,
  storageKey: PORTFOLIO_COLUMN_STORAGE_KEY,
  orderStorageKey: PORTFOLIO_COLUMN_ORDER_STORAGE_KEY,
  defaultSort: { key: "position", direction: "asc" },
  rowDetail: portfolioStockColumns.rowDetail,
  statusElement: statusEl,
  loadPreferences: async () => {
    const response = await fetch("/api/preferences/portfolio-table-columns");
    if (!response.ok) throw new Error("Unable to load portfolio table columns.");
    return response.json();
  },
  savePreferences: async (_scope, preferences) => {
    const response = await fetch("/api/preferences/portfolio-table-columns", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(preferences),
    });
    if (!response.ok) throw new Error("Unable to save portfolio table columns.");
  },
  columns: [
    { key: "position", label: "#", sort: (holding) => holding.position, sortFirst: "asc", render: (holding) => formatNumber(holding.position, 0) },
    {
      key: "company",
      label: "Company",
      sort: (holding) => holding.company_name,
      render: (holding) => {
        const logo = holding.logo
          ? `<img class="logo" src="${escapeHtml(holding.logo)}" alt="" loading="lazy" onerror="this.hidden=true" />`
          : "";
        return `<div class="company-cell">${logo}<div><strong class="company-name">${escapeHtml(
          holding.company_name
        )}</strong><span class="ticker">${escapeHtml(holding.ticker)}</span></div></div>`;
      },
    },
    { key: "score", label: "Score", sort: (holding) => holding.score, render: (holding) => `<strong>${formatNumber(holding.score)}</strong>` },
    { key: "scorePercentile", label: "Score Percentile", sort: (holding) => holding.score_percentile, render: (holding) => `${formatNumber(holding.score_percentile, 1)}%` },
    { key: "marketCap", label: "Market Cap", sort: (holding) => holding.market_cap_value, render: (holding) => formatMarketCap(holding.market_cap_value) },
    { key: "multiplier", label: "Score Multiplier", sort: (holding) => holding.score_multiplier, render: (holding) => `${formatNumber(holding.score_multiplier, 2)}x` },
    {
      key: "adjustedMarketCap",
      label: "Adjusted Weight Basis",
      sort: (holding) => holding.adjusted_weighting_value ?? holding.adjusted_market_cap,
      render: (holding, _index, context) => {
        const value = holding.adjusted_weighting_value ?? holding.adjusted_market_cap;
        if (context.baseWeighting === "equal") return `${formatNumber(value, 2)}x`;
        // Square root of the market cap in $ billions, so the numbers stay readable.
        if (context.baseWeighting === "sqrt_market_cap") return `${formatNumber(value / Math.sqrt(1e9), 2)} √$B`;
        return formatMarketCap(value);
      },
    },
    { key: "weight", label: "Weight", cellClass: "portfolio-weight", sort: (holding) => holding.portfolio_weight, render: (holding) => `${formatNumber(holding.portfolio_weight, 4)}%` },
    { key: "weightUplift", label: "Weight Uplift", cellClass: "portfolio-weight", sort: (holding) => holding.weight_uplift, render: (holding) => `${formatNumber(holding.weight_uplift, 2)}x` },
    ...portfolioStockColumns.columns,
  ],
});
portfolioStockColumns.attach(portfolioTable);

// Both bar columns share one scale, so their bars can be compared with each other.
function shareBar(percent, { longest }) {
  const text = percent > 0 && percent < 0.1 ? "<0.1%" : `${formatNumber(percent, 1)}%`;
  return `<div class="share-bar"><i><b style="width:${longest ? percent / longest * 100 : 0}%"></b></i><span>${text}</span></div>`;
}
const capRangeTable = new DataTable({
  table: document.querySelector(".cap-range-table"),
  body: document.querySelector("#capRangeRows"),
  selector: document.querySelector("#capRangeColumnSelector"),
  selectorOptions: document.querySelector("#capRangeColumnSelectorOptions"),
  resetColumnsButton: document.querySelector("#resetCapRangeColumnsButton"),
  resetOrderButton: document.querySelector("#resetCapRangeColumnOrderButton"),
  storageKey: "portfolio-cap-range-columns",
  defaultSort: { key: "range", direction: "desc" },
  statusElement: statusEl,
  columns: [
    { key: "range", label: "Market Cap", sort: (row) => row.floor, render: (row) => escapeHtml(row.label) },
    { key: "stocks", label: "Stocks", sort: (row) => row.stocks, render: (row) => formatNumber(row.stocks, 0) },
    { key: "stockPercent", label: "% of Stocks", sort: (row) => row.stockPercent, render: (row, _index, context) => shareBar(row.stockPercent, context) },
    { key: "weightPercent", label: "% of Weight", sort: (row) => row.weightPercent, render: (row, _index, context) => shareBar(row.weightPercent, context) },
  ],
});

const BASE_WEIGHTINGS = {
  market_cap: { label: "Market Cap", phrase: "market-cap" },
  sqrt_market_cap: { label: "√ Market Cap", phrase: "square-root-of-market-cap" },
  equal: { label: "Equal Weight", phrase: "equal" },
};

// Worked out by the server from saved betas, with the S&P 500 done the same way to compare with.
async function showBeta(holdings) {
  const value = document.querySelector("#portfolioBeta"), note = document.querySelector("#portfolioBetaNote");
  try {
    const response = await fetch("/api/portfolio-beta", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ holdings: holdings.map(({ ticker, portfolio_weight }) => ({ ticker, portfolio_weight })) }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Beta is unavailable.");
    if (result.beta === null) { note.textContent = "No betas saved yet"; return; }
    value.textContent = result.beta.toFixed(2);
    note.textContent = `${result.market_beta === null ? "" : `S&P 500 the same way: ${result.market_beta.toFixed(2)}. `}Covers ${formatNumber(result.beta_share, 1)}% of the weight`;
  } catch (error) { note.textContent = error.message; }
}

function renderPortfolio(portfolio) {
  exportPortfolio = portfolio;
  exportOrders = draftOrders(portfolio.holdings);
  renderIbkrOrders();
  document.querySelector("#openIbkrExport").disabled = false;
  const baseWeighting = Object.hasOwn(BASE_WEIGHTINGS, portfolio.base_weighting)
    ? portfolio.base_weighting
    : "market_cap";
  document.title = `${portfolio.name} - Portfolio`;
  document.querySelector("#portfolioTitle").textContent = portfolio.name;
  document.querySelector("#portfolioSubtitle").textContent =
    `Top ${formatNumber(portfolio.market_cap_limit, 0)} by market cap, then scores at or above the ${formatNumber(portfolio.minimum_score_percentile)}th percentile, starting from ${BASE_WEIGHTINGS[baseWeighting].phrase} weights.`;
  document.querySelector("#portfolioRun").textContent = portfolio.run_name;
  document.querySelector("#portfolioUniverse").textContent = `Top ${formatNumber(portfolio.market_cap_limit, 0)}`;
  document.querySelector("#portfolioBaseWeighting").textContent = BASE_WEIGHTINGS[baseWeighting].label;
  document.querySelector("#portfolioPercentile").textContent = `${formatNumber(portfolio.minimum_score_percentile)}th`;
  document.querySelector("#portfolioMultiplier").textContent = `${formatNumber(portfolio.maximum_multiplier)}x`;
  document.querySelector("#portfolioHoldingCount").textContent = formatNumber(portfolio.holding_count, 0);
  const totalWeight = portfolio.holdings.reduce((sum, holding) => sum + holding.portfolio_weight, 0);
  document.querySelector("#portfolioAverageScore").textContent = totalWeight
    ? formatNumber(portfolio.holdings.reduce((sum, holding) => sum + holding.score * holding.portfolio_weight, 0) / totalWeight, 1)
    : "--";
  showBeta(portfolio.holdings);
  backToRunButton.addEventListener("click", () => {
    window.location.href = `/run.html?id=${encodeURIComponent(portfolio.run_id)}`;
  });
  portfolioTable.setContext({ baseWeighting });
  portfolioTable.setRows(portfolio.holdings, { emptyMessage: "No holdings match these portfolio rules." });
  document.querySelector("#holdingsTabCount").textContent = formatNumber(portfolio.holdings.length, 0);
  const ranges = marketCapRanges(portfolio.holdings);
  capRangeTable.setContext({ longest: Math.max(0, ...ranges.flatMap((row) => [row.stockPercent, row.weightPercent])) });
  capRangeTable.setRows(ranges, { emptyMessage: "No holdings match these portfolio rules." });
  financials.setHoldings(portfolio.holdings);
  industries.setPortfolio(portfolio);
  statusEl.textContent = "";
  showPortfolioView();
}

function loadPortfolio() {
  const storedPortfolio = window.sessionStorage.getItem(PORTFOLIO_PREVIEW_STORAGE_KEY);
  if (!storedPortfolio) {
    throw new Error("This one-time portfolio is no longer available. Build it again from a run.");
  }
  const portfolio = JSON.parse(storedPortfolio);
  if (!portfolio || !Array.isArray(portfolio.holdings)) {
    throw new Error("This one-time portfolio is unavailable. Build it again from a run.");
  }
  renderPortfolio(portfolio);
}

try {
  await portfolioTable.initialize();
  loadPortfolio();
} catch (error) {
  statusEl.textContent = error.message;
  portfolioTable.setRows([], { emptyMessage: "Portfolio composition is unavailable." });
}
