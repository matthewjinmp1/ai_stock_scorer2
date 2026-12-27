// Run page, Industries tab: how a run's scores differ by sector or industry. Each stock has one of each
// (company_sectors, from Yahoo); the scores come with /api/runs/<id>/market-cap-points.
import { DataTable } from "./data-table.js";
import { escapeHtml, searchMatches } from "./common.js";

const GROUP_KEY = "run-industries-group";
const MIN_KEY = "run-industries-min-stocks";
const NONE = "Not classified";

const mean = (values) => (values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null);

/** The value a given part (0 to 1) of the way through sorted numbers. */
function quantile(sorted, part) {
  if (!sorted.length) return null;
  const at = (sorted.length - 1) * part, low = Math.floor(at);
  return sorted[low] + (sorted[Math.min(low + 1, sorted.length - 1)] - sorted[low]) * (at - low);
}

/** One row per sector or industry (`by`), from a run's scored stocks. */
export function industryRows(points, by) {
  const groups = new Map();
  for (const point of points) {
    const name = point[by] || NONE;
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name).push(point);
  }
  const runAverage = mean(points.map((point) => point.score));
  const capOf = (list) => list.reduce((sum, point) => sum + (Number(point.market_cap) || 0), 0);
  const runCap = capOf(points);
  return [...groups].map(([name, members]) => {
    const stocks = [...members].sort((a, b) => b.score - a.score || (b.market_cap || 0) - (a.market_cap || 0));
    const scores = stocks.map((point) => point.score).reverse();
    const cap = capOf(stocks), average = mean(scores);
    const shareOf = (test) => (stocks.filter((point) => test(point.percentile)).length / stocks.length) * 100;
    return {
      name, stocks, count: stocks.length, sector: by === "industry" ? stocks[0].sector || "" : "",
      share: (stocks.length / points.length) * 100, capShare: runCap ? (cap / runCap) * 100 : null,
      average, versusRun: average - runAverage,
      weighted: cap ? stocks.reduce((sum, point) => sum + point.score * (Number(point.market_cap) || 0), 0) / cap : null,
      low: scores[0], q1: quantile(scores, 0.25), median: quantile(scores, 0.5), q3: quantile(scores, 0.75), high: scores[scores.length - 1],
      deviation: stocks.length > 1 ? Math.sqrt(scores.reduce((sum, score) => sum + (score - average) ** 2, 0) / (stocks.length - 1)) : null,
      above50: shareOf((value) => value >= 50), top25: shareOf((value) => value >= 75), bottom25: shareOf((value) => value <= 25),
      best: stocks[0], worst: stocks[stocks.length - 1],
    };
  });
}

/** Percent of the differences between scores that the grouping accounts for, corrected for how
 * much many small groups would seem to explain by chance. Unclassified stocks are left out. */
export function explainedByGroup(rows) {
  const known = rows.filter((row) => row.name !== NONE);
  const count = known.reduce((sum, row) => sum + row.count, 0);
  if (known.length < 2 || count <= known.length) return null;
  const average = known.reduce((sum, row) => sum + row.average * row.count, 0) / count;
  const between = known.reduce((sum, row) => sum + row.count * (row.average - average) ** 2, 0);
  const within = known.reduce((sum, row) => sum + row.stocks.reduce((part, point) => part + (point.score - row.average) ** 2, 0), 0);
  if (between + within === 0) return null;
  const chance = (known.length - 1) * (within / (count - known.length));
  return Math.max(0, (between - chance) / (between + within)) * 100;
}

const one = (value) => (value === null ? "--" : value.toFixed(1));
const whole = (value) => (value === null ? "--" : `${Math.round(value)}%`);

/** Lowest to highest score as a line, the middle half as a bar, the median as a tick. */
function spreadSvg(row, scale) {
  const x = (value) => (4 + ((value - scale.low) / (scale.high - scale.low || 1)) * 142).toFixed(1);
  const title = `Lowest ${one(row.low)}, middle half ${one(row.q1)} to ${one(row.q3)}, median ${one(row.median)}, highest ${one(row.high)}. Dashed line: run average ${one(scale.average)}`;
  return `<svg class="score-spread" viewBox="0 0 150 20" width="150" height="20" role="img" aria-label="${title}"><title>${title}</title>`
    + `<line class="run-average" x1="${x(scale.average)}" x2="${x(scale.average)}" y1="0" y2="20"/>`
    + `<line class="reach" x1="${x(row.low)}" x2="${x(row.high)}" y1="10" y2="10"/>`
    + `<rect class="middle" x="${x(row.q1)}" y="5" width="${Math.max(2, x(row.q3) - x(row.q1)).toFixed(1)}" height="10" rx="2"/>`
    + `<line class="median" x1="${x(row.median)}" x2="${x(row.median)}" y1="3" y2="17"/></svg>`;
}

export function createRunIndustries({ responseUrl, shortMarketCap }) {
  const $ = (selector) => document.querySelector(selector);
  const status = $("#industryStatus"), search = $("#industrySearchInput"), minimum = $("#industryMinInput");
  const buttons = [...document.querySelectorAll("[data-industry-group]")];
  let by = localStorage.getItem(GROUP_KEY) === "industry" ? "industry" : "sector";
  let points = [], scale = { low: 0, high: 100, average: 50 }, open = null;
  minimum.value = localStorage.getItem(MIN_KEY) || "3";

  const stockCell = (point) => `<span title="${escapeHtml(point.company || "")}">${escapeHtml(point.ticker)}</span> <span class="muted">${one(point.score).replace(".0", "")}</span>`;
  const table = new DataTable({
    table: $("#industryTable"),
    body: $("#industryRows"),
    selector: $("#industryColumnSelector"),
    selectorOptions: $("#industryColumnSelectorOptions"),
    resetColumnsButton: $("#resetIndustryColumnsButton"),
    resetOrderButton: $("#resetIndustryColumnOrderButton"),
    storageKey: "run-industries-columns",
    defaultSort: { key: "average", direction: "desc" },
    statusElement: status,
    rowDetail: (row) => (open === row.name
      ? `<div class="industry-stocks">${row.stocks.map((point) =>
        `<a href="${escapeHtml(responseUrl(point))}" title="${escapeHtml(point.company || "")}">${escapeHtml(point.ticker)} <strong>${one(point.score).replace(".0", "")}</strong></a>`).join("")}</div>`
      : null),
    columns: [
      {
        key: "name", label: "Name", cellClass: "industry-name", sort: (row) => row.name,
        render: (row) => `<button type="button" class="industry-open" data-industry-open="${escapeHtml(row.name)}" aria-expanded="${open === row.name}" title="Show its stocks">${escapeHtml(row.name)}</button>`
          + (row.sector ? `<span class="ticker">${escapeHtml(row.sector)}</span>` : ""),
      },
      { key: "count", label: "Stocks", sort: (row) => row.count, render: (row) => row.count.toLocaleString() },
      { key: "share", label: "% of Stocks", defaultVisible: false, sort: (row) => row.share, render: (row) => `${one(row.share)}%` },
      { key: "capShare", label: "% of Market Cap", sort: (row) => row.capShare, render: (row) => (row.capShare === null ? "--" : `${one(row.capShare)}%`) },
      { key: "average", label: "Avg Score", sort: (row) => row.average, render: (row) => `<strong>${one(row.average)}</strong>` },
      { key: "capWeighted", label: "Cap-Weighted Avg", sort: (row) => row.weighted, render: (row) => `<strong>${one(row.weighted)}</strong>` },
      {
        key: "versusRun", label: "vs Run", sort: (row) => row.versusRun,
        render: (row) => `<span class="${row.versusRun >= 0 ? "is-up" : "is-down"}">${row.versusRun >= 0 ? "+" : "−"}${one(Math.abs(row.versusRun))}</span>`,
      },
      { key: "median", label: "Median", defaultVisible: false, sort: (row) => row.median, render: (row) => one(row.median) },
      { key: "spread", label: "Score Spread", sort: (row) => row.median, render: (row) => spreadSvg(row, scale) },
      { key: "deviation", label: "Std Dev", defaultVisible: false, sort: (row) => row.deviation, render: (row) => one(row.deviation) },
      { key: "above50", label: "In Top Half", sort: (row) => row.above50, render: (row) => whole(row.above50) },
      { key: "top25", label: "In Top 25%", sort: (row) => row.top25, render: (row) => whole(row.top25) },
      { key: "bottom25", label: "In Bottom 25%", defaultVisible: false, sort: (row) => row.bottom25, render: (row) => whole(row.bottom25) },
      { key: "best", label: "Highest", sort: (row) => row.high, render: (row) => stockCell(row.best) },
      { key: "worst", label: "Lowest", sort: (row) => row.low, render: (row) => stockCell(row.worst) },
      { key: "cap", label: "Median Cap", defaultVisible: false, sort: (row) => medianCap(row), render: (row) => (medianCap(row) ? escapeHtml(shortMarketCap(medianCap(row))) : "--") },
    ],
  });
  const medianCap = (row) => quantile(row.stocks.map((point) => Number(point.market_cap)).filter((cap) => cap > 0).sort((a, b) => a - b), 0.5);

  function render() {
    buttons.forEach((button) => {
      button.classList.toggle("is-active", button.dataset.industryGroup === by);
      button.setAttribute("aria-selected", String(button.dataset.industryGroup === by));
    });
    const word = by === "sector" ? "sector" : "industry", words = by === "sector" ? "sectors" : "industries";
    table.columnMap.get("name").label = by === "sector" ? "Sector" : "Industry";
    const all = industryRows(points, by);
    const least = Math.max(1, Number(minimum.value) || 1), query = search.value.trim();
    // A search also finds groups too small to list otherwise, by their name or any stock in them.
    const shown = all.filter((row) => (query
      ? searchMatches(query, row.name, row.sector, ...row.stocks.flatMap((point) => [point.ticker, point.company]))
      : row.count >= least));
    table.setRows(shown, { emptyMessage: points.length ? `No ${words} match.` : "No scored stocks in this run yet." });
    const small = query ? 0 : all.length - shown.length;
    status.textContent = small ? `${small} ${small === 1 ? word : words} with fewer than ${least} stocks not shown.` : "";

    const ranked = all.filter((row) => row.count >= least && row.name !== NONE).sort((a, b) => b.average - a.average);
    const explained = explainedByGroup(all);
    const tile = (label, value, note) => `<article class="metric-card"><span>${label}</span><strong>${escapeHtml(value)}</strong><small class="metric-note">${escapeHtml(note)}</small></article>`;
    $("#industryTiles").innerHTML = points.length ? [
      tile("Run Average", one(scale.average), `${one(industryRows(points.map((point) => ({ ...point, all: "All" })), "all")[0].weighted)} cap-weighted, ${points.length.toLocaleString()} stocks`),
      ...(ranked.length > 1 ? [
        tile(`Highest ${word}`, ranked[0].name, `${one(ranked[0].average)} average`),
        tile(`Lowest ${word}`, ranked[ranked.length - 1].name, `${one(ranked[ranked.length - 1].average)} average`),
      ] : []),
      ...(explained === null ? [] : [tile(`Explained by ${word}`, whole(explained), `of score differences; the rest is within ${words}`)]),
    ].join("") : "";
  }

  buttons.forEach((button) => button.addEventListener("click", () => {
    by = button.dataset.industryGroup;
    localStorage.setItem(GROUP_KEY, by);
    open = null;
    render();
  }));
  search.addEventListener("input", render);
  minimum.addEventListener("input", () => { if (Number(minimum.value) >= 1) localStorage.setItem(MIN_KEY, minimum.value); render(); });
  $("#industryRows").addEventListener("click", (event) => {
    const button = event.target.closest("[data-industry-open]");
    if (!button) return;
    open = open === button.dataset.industryOpen ? null : button.dataset.industryOpen;
    table.renderBody();
  });

  return {
    initialize: () => table.initialize(),
    setLoading: () => table.setLoading("Loading scores..."),
    fail(message) { status.textContent = message; },
    show(next) {
      points = next;
      const scores = points.map((point) => point.score);
      scale = { low: Math.min(...scores, 100), high: Math.max(...scores, 0), average: mean(scores) ?? 50 };
      render();
    },
  };
}
