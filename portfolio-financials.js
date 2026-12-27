// The portfolio page's Financials tab: every holding's reported figures added together
// (portfolio_financials.py, from the SEC data the SEC Financials app keeps).
import { DataTable } from "./data-table.js";
import { escapeHtml } from "./common.js";

const BASIS_KEY = "ai-stock-scorer-financials-basis";
const AMOUNT_KEY = "ai-stock-scorer-financials-amount";
const STATEMENT_KEY = "ai-stock-scorer-financials-statement";
const GROWTH_KEY = "ai-stock-scorer-financials-show-growth";
const MARGIN_KEY = "ai-stock-scorer-financials-show-margins";
const DEFAULT_AMOUNT = 10000;
const FIRST_YEAR = 2010, YEARS_SHOWN = 5;

/** 1234567 -> "$1.23 M"; small amounts in full, with cents only under $10. */
export function money(value) {
  if (value === null || value === undefined || !Number.isFinite(value)) return "--";
  const size = Math.abs(value), sign = value < 0 ? "-" : "";
  for (const [unit, name] of [[1e12, "T"], [1e9, "B"], [1e6, "M"]]) {
    if (size >= unit) return `${sign}$${(size / unit).toFixed(size / unit >= 100 ? 0 : size / unit >= 10 ? 1 : 2)} ${name}`;
  }
  const digits = size > 0 && size < 10 ? 2 : 0;
  return `${sign}$${size.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
}

const percent = (value, digits = 1) => (Number.isFinite(value) ? `${value.toFixed(digits).replace(/^-(0\.?0*)$/, "$1")}%` : "--");
const multiple = (value) => (Number.isFinite(value) ? `${value.toFixed(1)}x` : "--");

/** One table row per line item of a statement, its amounts scaled to the money invested. */
export function financialRows(data, statement, basis, amount) {
  const scale = basis === "share" ? amount : 1;
  return data.lines.filter((line) => line.statement === statement).map((line, order) => {
    const cells = {};
    for (const [period, values] of Object.entries(data.bases[basis].periods)) {
      const cell = values[line.key];
      if (cell) cells[period] = { ...cell, value: line.kind === "money" ? cell.value * scale : cell.value };
    }
    return { ...line, order, cells };
  });
}

/** What to say about a cell that is partly estimated; nothing when that part is too small to matter. */
export function estimateNote(row, cell) {
  if (!(cell.estimated >= 1)) return "";
  return `${percent(cell.estimated, 0)} of this is estimated: ${cell.companies} companies report it, and the rest are ${row.key === "operatingIncome" ? "worked out from their own pretax income" : `given their sector's average percent of ${row.statement === "balance" ? "total assets" : "revenue"}`}`;
}

/** A line's amount in one period, with its growth and its share of revenue (or assets) under it when asked for. */
export function financialCell(row, cell, show) {
  if (!cell) return "--";
  if (row.kind !== "money") return percent(cell.value);
  const growth = show.growth && Number.isFinite(cell.growth) ? `<span class="ticker">${cell.growth > 0 ? "+" : ""}${percent(cell.growth)}</span>` : "";
  const margin = show.margin && Number.isFinite(cell.margin)
    ? `<span class="ticker" title="Percent of ${row.statement === "balance" ? "total assets" : "revenue"}">${percent(cell.margin)}</span>` : "";
  const guess = estimateNote(row, cell);
  return `<strong${guess ? ` title="${escapeHtml(guess)}"` : ""}>${guess ? "~" : ""}${money(cell.value)}</strong>${growth}${margin}`;
}

function periodColumn(key, label, defaultVisible, show) {
  return {
    key, label, defaultVisible, cellClass: "financials-number",
    sort: (row) => row.cells[key]?.value,
    render: (row) => financialCell(row, row.cells[key], show),
  };
}

export function mountFinancials() {
  const $ = (id) => document.querySelector(`#${id}`);
  const status = $("financialsStatus"), basisSelect = $("financialsBasis"), amountInput = $("financialsAmount");
  const toggles = { growth: [$("financialsShowGrowth"), GROWTH_KEY], margin: [$("financialsShowMargins"), MARGIN_KEY] };
  const show = {};
  for (const [name, [input, key]] of Object.entries(toggles)) {
    show[name] = input.checked = localStorage.getItem(key) !== "off";
    input.addEventListener("change", () => {
      show[name] = input.checked;
      localStorage.setItem(key, input.checked ? "on" : "off");
      render();
    });
  }
  const lastYear = new Date().getFullYear() - 1;
  const years = Array.from({ length: lastYear - FIRST_YEAR + 1 }, (_, index) => FIRST_YEAR + index);
  const table = new DataTable({
    table: document.querySelector(".financials-table"),
    body: $("financialsRows"),
    selector: $("financialsColumnSelector"),
    selectorOptions: $("financialsColumnSelectorOptions"),
    resetColumnsButton: $("resetFinancialsColumnsButton"),
    resetOrderButton: $("resetFinancialsColumnOrderButton"),
    storageKey: "portfolio-financials-columns",
    defaultSort: { key: "line", direction: "asc" },
    statusElement: status,
    columns: [
      { key: "line", label: "Line", sort: (row) => row.order, render: (row) => (row.kind === "money" ? `<strong>${escapeHtml(row.label)}</strong>` : escapeHtml(row.label)) },
      ...years.map((year) => periodColumn(String(year), String(year), year > lastYear - YEARS_SHOWN, show)),
      periodColumn("ttm", "Last 12 Months", true, show),
      {
        key: "coverage", label: "Weight Reporting", cellClass: "financials-number",
        sort: (row) => row.cells.ttm?.weight,
        render: (row) => (row.cells.ttm?.weight === undefined ? "" : `${percent(row.cells.ttm.weight, 0)}<span class="ticker">${row.cells.ttm.companies} stocks</span>`),
      },
    ],
  });
  let data = null, holdings = null, asked = false;
  const statementTabs = [...document.querySelectorAll("[data-statement]")];
  const savedStatement = localStorage.getItem(STATEMENT_KEY);
  let statement = statementTabs.some((tab) => tab.dataset.statement === savedStatement) ? savedStatement : "income";
  statementTabs.forEach((tab) => tab.addEventListener("click", () => {
    statement = tab.dataset.statement;
    localStorage.setItem(STATEMENT_KEY, statement);
    render();
  }));

  const basis = () => (basisSelect.value === "whole" ? "whole" : "share");
  const amount = () => (Number(amountInput.value) > 0 ? Number(amountInput.value) : DEFAULT_AMOUNT);
  basisSelect.value = localStorage.getItem(BASIS_KEY) === "whole" ? "whole" : "share";
  amountInput.value = localStorage.getItem(AMOUNT_KEY) || DEFAULT_AMOUNT;

  function render() {
    statementTabs.forEach((tab) => {
      tab.classList.toggle("is-active", tab.dataset.statement === statement);
      tab.setAttribute("aria-selected", String(tab.dataset.statement === statement));
    });
    $("financialsAmountField").hidden = basis() !== "share";
    if (!data) return;
    const { ratios, periods } = data.bases[basis()];
    const formats = { ps: multiple, pe: multiple, pfcf: multiple, dividendYield: (value) => percent(value, 2), buybackYield: (value) => percent(value, 2), shareholderYield: (value) => percent(value, 2) };
    for (const [key, format] of Object.entries(formats)) $(`financials-${key}`).textContent = format(ratios[key] ?? NaN);
    $("financials-growth").textContent = percent(periods.ttm.revenue?.growth ?? NaN);
    $("financials-margin").textContent = percent(periods.ttm.netIncome?.margin ?? NaN);
    // A balance is a moment, not twelve months.
    table.columnMap.get("ttm").label = statement === "balance" ? "Latest" : "Last 12 Months";
    table.setRows(financialRows(data, statement, basis(), amount()), { emptyMessage: "No figures for these holdings." });
    const missing = data.missing.map((item) => `${item.ticker} (${item.reason})`);
    $("financialsNote").textContent =
      `${data.covered.toLocaleString("en-US")} of ${data.holdings.toLocaleString("en-US")} holdings, ${percent(data.coveredWeight)} of the weight. `
      + (missing.length ? `Left out: ${missing.slice(0, 6).join(", ")}${missing.length > 6 ? ` and ${missing.length - 6} more` : ""}. ` : "")
      + "~ is partly estimated: companies that don't report a line get their sector's average margin. "
      + "Past years show today's holdings. Growth compares only companies with both years. "
      + `SEC filings, refreshed ${new Date(data.fetchedAt * 1000).toLocaleDateString("en-US", { month: "short", day: "numeric" })}.`;
  }

  basisSelect.addEventListener("change", () => { localStorage.setItem(BASIS_KEY, basis()); render(); });
  amountInput.addEventListener("input", () => { if (Number(amountInput.value) > 0) localStorage.setItem(AMOUNT_KEY, amountInput.value); render(); });

  return {
    setHoldings(next) { holdings = next; },
    /** Called whenever the tab is showing: asks the server once. */
    async show() {
      render();
      if (asked || !holdings?.length) return;
      asked = true;
      status.textContent = "Adding up the holdings' financials...";
      try {
        await table.initialize();
        const response = await fetch("/api/portfolio-financials", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ holdings: holdings.map(({ ticker, portfolio_weight, market_cap_value }) => ({ ticker, portfolio_weight, market_cap_value })) }),
        });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.error || "The financials could not be loaded.");
        data = payload;
        status.textContent = "";
        render();
      } catch (error) {
        asked = false; // opening the tab again tries again
        status.textContent = error.message;
      }
    },
  };
}
