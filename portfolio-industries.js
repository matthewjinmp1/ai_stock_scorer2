// The portfolio page's Industries tab: how the portfolio's weight spreads across sectors or industries,
// next to the companies it was picked from weighted by market cap. Sectors and industries come with the
// run's scores (/api/runs/<id>/market-cap-points), so nothing outside this app is contacted.
import { DataTable } from "./data-table.js";
import { escapeHtml, searchMatches } from "./common.js";

const GROUP_KEY = "ai-stock-scorer-portfolio-industry-group";
const NONE = "Not classified";

/** One row per sector or industry (`by`) found among the companies the portfolio was picked from. */
export function portfolioIndustryRows(holdings, points, universeSize, by) {
  const universe = points.filter((point) => Number(point.market_cap) > 0)
    .sort((a, b) => b.market_cap - a.market_cap).slice(0, universeSize || points.length);
  const labels = new Map(points.map((point) => [point.ticker, point]));
  const totalWeight = holdings.reduce((sum, holding) => sum + (Number(holding.portfolio_weight) || 0), 0);
  const totalCap = universe.reduce((sum, point) => sum + point.market_cap, 0);
  const groups = new Map();
  const groupOf = (point) => {
    const name = point?.[by] || NONE;
    if (!groups.has(name)) groups.set(name, { name, sector: by === "industry" ? point?.sector || "" : "", stocks: [], available: 0, cap: 0 });
    return groups.get(name);
  };
  for (const point of universe) {
    const group = groupOf(point);
    group.available += 1;
    group.cap += point.market_cap;
  }
  for (const holding of holdings) {
    groupOf(labels.get(holding.ticker)).stocks.push({
      ticker: holding.ticker, company: holding.company_name, score: Number(holding.score),
      weight: totalWeight ? (Number(holding.portfolio_weight) || 0) / totalWeight * 100 : 0,
    });
  }
  return [...groups.values()].map(({ cap, ...group }) => {
    const { stocks } = group;
    stocks.sort((a, b) => b.weight - a.weight);
    const weight = stocks.reduce((sum, stock) => sum + stock.weight, 0), marketWeight = totalCap ? cap / totalCap * 100 : 0;
    return {
      ...group, count: stocks.length, weight, marketWeight, difference: weight - marketWeight,
      stockPercent: holdings.length ? stocks.length / holdings.length * 100 : 0,
      average: stocks.length ? stocks.reduce((sum, stock) => sum + stock.score, 0) / stocks.length : null,
      weighted: weight ? stocks.reduce((sum, stock) => sum + stock.score * stock.weight, 0) / weight : null,
    };
  });
}

const one = (value) => (value === null ? "--" : value.toFixed(1));
const share = (value) => (value > 0 && value < 0.1 ? "<0.1%" : `${value.toFixed(1)}%`);
const signed = (value) => `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(1)}`;

export function mountPortfolioIndustries({ shareBar }) {
  const $ = (id) => document.querySelector(`#${id}`);
  const status = $("industryStatus"), search = $("industrySearchInput");
  const buttons = [...document.querySelectorAll("[data-industry-group]")];
  let by = localStorage.getItem(GROUP_KEY) === "industry" ? "industry" : "sector";
  let portfolio = null, points = null, asked = false, open = null;
  const table = new DataTable({
    table: $("industryTable"),
    body: $("industryRows"),
    selector: $("industryColumnSelector"),
    selectorOptions: $("industryColumnSelectorOptions"),
    resetColumnsButton: $("resetIndustryColumnsButton"),
    resetOrderButton: $("resetIndustryColumnOrderButton"),
    storageKey: "portfolio-industries-columns",
    defaultSort: { key: "weight", direction: "desc" },
    statusElement: status,
    rowDetail: (row) => (open === row.name && row.count
      ? `<div class="industry-stocks">${row.stocks.map((stock) =>
        `<span title="${escapeHtml(`${stock.company}, score ${one(stock.score)}`)}">${escapeHtml(stock.ticker)} <strong>${stock.weight < 0.01 ? "<0.01" : stock.weight.toFixed(2)}%</strong></span>`).join("")}</div>`
      : null),
    columns: [
      {
        key: "name", label: "Name", cellClass: "industry-name", sort: (row) => row.name,
        render: (row) => (row.count
          ? `<button type="button" class="industry-open" data-industry-open="${escapeHtml(row.name)}" aria-expanded="${open === row.name}" title="Show its holdings">${escapeHtml(row.name)}</button>`
          : `<span class="muted">${escapeHtml(row.name)}</span>`)
          + (row.sector ? `<span class="ticker">${escapeHtml(row.sector)}</span>` : ""),
      },
      { key: "weight", label: "Weight", sort: (row) => row.weight, render: (row, _index, context) => shareBar(row.weight, context) },
      { key: "marketWeight", label: "Market Cap Weight", sort: (row) => row.marketWeight, render: (row) => share(row.marketWeight) },
      {
        key: "difference", label: "vs Market Cap", sort: (row) => row.difference,
        render: (row) => `<span class="${row.difference >= 0 ? "is-up" : "is-down"}">${signed(row.difference)}</span>`,
      },
      { key: "count", label: "Stocks Held", sort: (row) => row.count, render: (row) => `${row.count} <span class="muted">of ${row.available}</span>` },
      { key: "stockPercent", label: "% of Stocks", defaultVisible: false, sort: (row) => row.stockPercent, render: (row) => share(row.stockPercent) },
      { key: "average", label: "Avg Score", sort: (row) => row.average, render: (row) => one(row.average) },
      { key: "weighted", label: "Weighted Avg Score", sort: (row) => row.weighted, render: (row) => `<strong>${one(row.weighted)}</strong>` },
      {
        key: "top", label: "Largest Holding", sort: (row) => row.stocks[0]?.weight,
        render: (row) => (row.count ? `<span title="${escapeHtml(row.stocks[0].company)}">${escapeHtml(row.stocks[0].ticker)}</span> <span class="muted">${share(row.stocks[0].weight)}</span>` : "--"),
      },
    ],
  });

  function render() {
    buttons.forEach((button) => {
      button.classList.toggle("is-active", button.dataset.industryGroup === by);
      button.setAttribute("aria-selected", String(button.dataset.industryGroup === by));
    });
    if (!points) return;
    const words = by === "sector" ? "sectors" : "industries";
    table.columnMap.get("name").label = by === "sector" ? "Sector" : "Industry";
    const all = portfolioIndustryRows(portfolio.holdings, points, portfolio.market_cap_limit, by);
    const query = search.value.trim();
    const shown = all.filter((row) => searchMatches(query, row.name, row.sector, ...row.stocks.flatMap((stock) => [stock.ticker, stock.company])));
    table.setContext({ longest: Math.max(0, ...all.map((row) => row.weight)) });
    table.setRows(shown, { emptyMessage: `No ${words} match.` });

    const known = all.filter((row) => row.name !== NONE);
    const top = (value) => known.reduce((best, row) => (!best || value(row) > value(best) ? row : best), null);
    const tile = (label, value, note) => `<article class="metric-card"><span>${label}</span><strong>${escapeHtml(value)}</strong><small class="metric-note">${escapeHtml(note)}</small></article>`;
    const largest = top((row) => row.weight), over = top((row) => row.difference), under = top((row) => -row.difference);
    const compared = (row) => `${share(row.weight)} vs ${share(row.marketWeight)} by market cap`;
    $("industryTiles").innerHTML = known.length ? [
      tile("Largest", largest.name, `${share(largest.weight)} of the portfolio`),
      tile("Most Overweight", over.name, compared(over)),
      tile("Most Underweight", under.name, compared(under)),
      tile(by === "sector" ? "Sectors Held" : "Industries Held", `${known.filter((row) => row.count).length} of ${known.length}`, `${portfolio.holdings.length.toLocaleString()} stocks`),
    ].join("") : "";
  }

  buttons.forEach((button) => button.addEventListener("click", () => {
    by = button.dataset.industryGroup;
    localStorage.setItem(GROUP_KEY, by);
    open = null;
    render();
  }));
  search.addEventListener("input", render);
  $("industryRows").addEventListener("click", (event) => {
    const button = event.target.closest("[data-industry-open]");
    if (!button) return;
    open = open === button.dataset.industryOpen ? null : button.dataset.industryOpen;
    table.renderBody();
  });

  return {
    setPortfolio(next) { portfolio = next; },
    /** Called whenever the tab is showing: asks the server once. */
    async show() {
      render();
      if (asked || !portfolio?.holdings.length) return;
      asked = true;
      status.textContent = "Loading industries...";
      try {
        await table.initialize();
        const response = await fetch(`/api/runs/${encodeURIComponent(portfolio.run_id)}/market-cap-points`);
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.error || "The industries could not be loaded.");
        points = payload.points;
        status.textContent = "";
        render();
      } catch (error) {
        asked = false; // opening the tab again tries again
        status.textContent = error.message;
      }
    },
  };
}
