// Run page, Compare tab: how closely this run's scores agree with another run's on the stocks
// both scored. The server does the matching and the correlations (/api/runs/<id>/compare).
import { DataTable, bindTablePagination } from "./data-table.js";
import { createStockColumns } from "./stock-columns.js";
import { escapeHtml, fetchJson, industryCell, searchMatches } from "./common.js";

const PICK_KEY = "run-compare-with"; // { run id: the run it was last compared with }
const SORT_KEY = "run-compare-sort";
const PAGE_SIZE = 100;
const $ = (selector) => document.querySelector(selector);

function stored(key) {
  try { return JSON.parse(localStorage.getItem(key)); } catch (_error) { return null; }
}
function store(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch (_error) {}
}
const has = (value) => value !== null && value !== undefined && Number.isFinite(Number(value));
const fixed = (value, digits) => has(value) ? Number(value).toFixed(digits) : "--";
const plain = (value) => has(value) ? Number(value).toLocaleString(undefined, { maximumFractionDigits: 1 }) : "--";

function signed(value) {
  if (!value) return "0";
  return `<span class="${value > 0 ? "is-up" : "is-down"}">${value > 0 ? "+" : "−"}${plain(Math.abs(value))}</span>`;
}

function agreementWord(value) {
  if (!has(value)) return "Needs at least 2 shared stocks";
  if (value >= 0.9) return "Almost the same order";
  if (value >= 0.7) return "Mostly agree";
  if (value >= 0.4) return "Partly agree";
  if (value > -0.2) return "Little agreement";
  return "Opposite views";
}

export function createRunCompare({ responseUrl, resultCompanyCell, formatMarketCap }) {
  const select = $("#compareRunSelect"), search = $("#compareSearchInput"), status = $("#compareStatus");
  const results = $("#compareResults"), chart = $("#compareChart"), tip = $("#compareTip");
  let run = null;
  let listed = { key: null, runs: [] };
  let data = null, dataKey = null;
  let page = 1;
  const savedSort = stored(SORT_KEY);
  let sort = savedSort && typeof savedSort.key === "string" && ["asc", "desc"].includes(savedSort.direction)
    ? savedSort : { key: "difference", direction: "desc" };

  const answerLink = (runId, ticker, label) => {
    const url = new URL(responseUrl({ ticker }), window.location.origin);
    url.searchParams.set("run", runId);
    return `<a class="details-link" href="${escapeHtml(url.pathname + url.search)}">${escapeHtml(label)}</a>`;
  };

  const extraColumns = createStockColumns({
    existing: ["score", "rank", "marketCap", "industry"],
    name: (row) => row.company,
    runId: () => data?.run_id,
    allRows: () => data?.stocks || [],
    refresh: () => renderTable(),
  });
  const columns = [
    { key: "company", label: "Company", sortKey: "company", render: (row) => resultCompanyCell({ ...row, company_name: row.company }) },
    { key: "score", label: "This Score", sortKey: "score", render: (row) => `<strong>${plain(row.score)}</strong>` },
    { key: "otherScore", label: "Other Score", sortKey: "other_score", render: (row) => `<strong>${plain(row.other_score)}</strong>` },
    { key: "difference", label: "Difference", sortKey: "difference", render: (row) => signed(row.difference) },
    { key: "rank", label: "This Rank", sortKey: "rank", render: (row) => plain(row.rank) },
    { key: "otherRank", label: "Other Rank", sortKey: "other_rank", render: (row) => plain(row.other_rank) },
    { key: "rankChange", label: "Rank Difference", sortKey: "rank_change", render: (row) => signed(row.rank_change) },
    { key: "marketCap", label: "Market Cap", sortKey: "market_cap", render: (row) => escapeHtml(formatMarketCap(row.market_cap)) },
    { key: "industry", label: "Industry", sortKey: "industry", render: (row) => industryCell(row.industry) },
    { key: "answer", label: "This Answer", cellClass: "search-cell", render: (row) => answerLink(data.run_id, row.ticker, "Open") },
    { key: "otherAnswer", label: "Other Answer", cellClass: "search-cell", render: (row) => answerLink(data.other_id, row.ticker, "Open") },
    ...extraColumns.columns,
  ];

  const table = new DataTable({
    table: $("#compareTable"),
    body: $("#compareRows"),
    selector: $("#compareColumnSelector"),
    selectorOptions: $("#compareColumnSelectorOptions"),
    resetColumnsButton: $("#resetCompareColumnsButton"),
    resetOrderButton: $("#resetCompareColumnOrderButton"),
    storageKey: "run-compare-table-columns",
    orderStorageKey: "run-compare-table-column-order",
    statusElement: status,
    onSort: (key) => {
      sort = sort.key === key
        ? { key, direction: sort.direction === "asc" ? "desc" : "asc" }
        : { key, direction: extraColumns.has(key) ? extraColumns.firstDirection(key) : ["company", "industry", "rank", "other_rank"].includes(key) ? "asc" : "desc" };
      store(SORT_KEY, sort);
      page = 1;
      renderTable();
    },
    rowDetail: extraColumns.rowDetail,
    columns,
  });
  extraColumns.attach(table);

  const updatePages = bindTablePagination({
    previousButton: $("#comparePreviousButton"),
    nextButton: $("#compareNextButton"),
    statusElement: $("#comparePageStatus"),
    onPageChange: (next) => {
      page = next;
      renderTable();
      const top = $("#compareTable").getBoundingClientRect().top + window.scrollY - ($(".app-header")?.offsetHeight || 0) - 8;
      if (window.scrollY > top) window.scrollTo({ top: Math.max(0, top) });
    },
  });

  function renderTable() {
    if (!data) return;
    const direction = sort.direction === "asc" ? 1 : -1;
    const isExtra = extraColumns.has(sort.key);
    const valueOf = (row) => isExtra ? extraColumns.value(row, sort.key) : row[sort.key];
    const isEmpty = (value) => value === null || value === undefined || value === "";
    const rows = data.stocks
      .filter((row) => searchMatches(search.value.trim(), row.company, row.ticker, row.industry))
      .sort((left, right) => {
        const a = valueOf(left), b = valueOf(right);
        if (isExtra && (isEmpty(a) || isEmpty(b))) return isEmpty(a) - isEmpty(b);
        const order = typeof a === "string" || typeof b === "string"
          ? String(a ?? "").localeCompare(String(b ?? ""), undefined, { sensitivity: "base" })
          : (a ?? -Infinity) - (b ?? -Infinity);
        return order * direction || (right.market_cap || 0) - (left.market_cap || 0);
      });
    const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
    page = Math.min(page, pages);
    table.setSortState(sort);
    table.setRows(rows.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE), {
      emptyMessage: data.stocks.length ? "No shared stocks match this search." : "These runs share no scored stocks.",
    });
    updatePages({ page, totalPages: pages });
    $("#comparePagination").hidden = pages < 2;
  }

  function renderTiles() {
    const tile = (label, value, note) =>
      `<article class="metric-card"><span>${label}</span><strong>${value}</strong><small class="metric-note">${note}</small></article>`;
    const lean = has(data.average) ? data.average - data.other_average : 0;
    $("#compareTiles").innerHTML = [
      tile("Correlation", fixed(data.correlation, 2), "Of the scores; 1 is a perfect match"),
      tile("Rank Correlation", fixed(data.rank_correlation, 2), agreementWord(data.rank_correlation)),
      tile("Shared Stocks", plain(data.shared), "Scored by both runs"),
      tile("Average Score", `${fixed(data.average, 1)} vs ${fixed(data.other_average, 1)}`,
        Math.abs(lean) < 0.05 ? "Same on average" : `This run scores ${Math.abs(lean).toFixed(1)} ${lean > 0 ? "higher" : "lower"}`),
      tile("Typical Gap", fixed(data.average_gap, 1), "Average points apart per stock"),
    ].join("");
  }

  // ---------- Scatter: this run across, the other run up ----------
  let dots = [];
  function renderChart() {
    const scores = data.stocks.flatMap((row) => [row.score, row.other_score]);
    chart.parentElement.hidden = scores.length < 4;
    dots = [];
    tip.hidden = true;
    if (scores.length < 4) return;
    // Measured after the card is shown: a hidden chart has no width.
    const width = Math.max(320, chart.clientWidth || 900), height = 380;
    const box = { left: 52, right: 18, top: 16, bottom: 46 };
    let low = Math.floor(Math.min(...scores) / 10) * 10, high = Math.ceil(Math.max(...scores) / 10) * 10;
    if (low === high) { low -= 10; high += 10; }
    const x = (value) => box.left + ((value - low) / (high - low)) * (width - box.left - box.right);
    const y = (value) => height - box.bottom - ((value - low) / (high - low)) * (height - box.top - box.bottom);
    const parts = [];
    for (let value = low; value <= high; value += 10) {
      parts.push(`<line class="grid" x1="${x(low)}" x2="${x(high)}" y1="${y(value)}" y2="${y(value)}"/>`,
        `<text x="${box.left - 8}" y="${y(value) + 4}" text-anchor="end">${value}</text>`,
        `<text x="${x(value)}" y="${height - box.bottom + 17}" text-anchor="middle">${value}</text>`);
    }
    parts.push(`<line class="same" x1="${x(low)}" y1="${y(low)}" x2="${x(high)}" y2="${y(high)}"/>`,
      `<text x="${(x(low) + x(high)) / 2}" y="${height - 8}" text-anchor="middle">${escapeHtml(`Score in this run (#${data.run_id})`)}</text>`,
      `<text transform="translate(14 ${(y(low) + y(high)) / 2}) rotate(-90)" text-anchor="middle">${escapeHtml(`Score in run #${data.other_id}`)}</text>`);
    dots = data.stocks.map((row) => ({ row, x: x(row.score), y: y(row.other_score) }));
    parts.push(...dots.map((dot) => `<circle class="dot" cx="${dot.x.toFixed(1)}" cy="${dot.y.toFixed(1)}" r="4.5"/>`));
    chart.setAttribute("viewBox", `0 0 ${width} ${height}`);
    chart.innerHTML = parts.join("");
    const circles = chart.querySelectorAll(".dot");
    dots.forEach((dot, index) => { dot.element = circles[index]; });
  }

  function clearHover() {
    tip.hidden = true;
    chart.querySelectorAll(".is-active").forEach((element) => element.classList.remove("is-active"));
  }
  chart.addEventListener("mousemove", (event) => {
    const area = chart.getBoundingClientRect();
    const px = event.clientX - area.left, py = event.clientY - area.top;
    let best = null, distance = 22 ** 2;
    for (const dot of dots) {
      const away = (dot.x - px) ** 2 + (dot.y - py) ** 2;
      if (away < distance) { best = dot; distance = away; }
    }
    clearHover();
    if (!best) return;
    best.element.classList.add("is-active");
    // Whole-number scores land on the same spot, so name every stock there.
    const same = dots.filter((dot) => dot.x === best.x && dot.y === best.y).map((dot) => dot.row);
    const names = same.length === 1 ? same[0].company : `${same.slice(0, 6).map((row) => row.ticker).join(", ")}${same.length > 6 ? ` and ${same.length - 6} more` : ""}`;
    tip.innerHTML = `<strong>${escapeHtml(names)}</strong><span>#${data.run_id}: ${plain(best.row.score)} · #${data.other_id}: ${plain(best.row.other_score)}</span>`;
    tip.hidden = false;
    tip.style.left = `${Math.max(4, Math.min(area.width - tip.offsetWidth - 4, best.x + 12))}px`;
    tip.style.top = `${Math.max(4, best.y - tip.offsetHeight - 10)}px`;
  });
  chart.addEventListener("mouseleave", clearHover);
  let resizeTimer = null;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { if (data && !results.hidden && chart.clientWidth) renderChart(); }, 120);
  });

  function optionText(other) {
    const model = other.model === "subagents" ? "AI Subagents" : other.model;
    return `#${other.id} ${other.name} · ${model} · ${plain(other.shared)} shared${has(other.correlation) ? ` · correlation ${fixed(other.correlation, 2)}` : ""}`;
  }

  function renderOptions() {
    const picked = String(stored(PICK_KEY)?.[run.id] ?? "");
    // Without a remembered choice, start with the run sharing the most stocks (the newest of equals).
    const fallback = listed.runs.reduce((top, other) => (!top || other.shared > top.shared ? other : top), null);
    const chosen = listed.runs.some((other) => String(other.id) === picked) ? picked : String(fallback?.id ?? "");
    select.innerHTML = listed.runs.map((other) =>
      `<option value="${other.id}">${escapeHtml(optionText(other))}</option>`).join("");
    select.value = chosen;
    select.disabled = !listed.runs.length;
    return chosen;
  }

  async function loadComparison(force = false) {
    const wanted = `${run.id}|${select.value}|${listed.key}`;
    if (!select.value) return;
    if (!force && dataKey === wanted) return;
    status.textContent = "Comparing...";
    try {
      const payload = await fetchJson(`/api/runs/${run.id}/compare/${select.value}`);
      if (wanted !== `${run.id}|${select.value}|${listed.key}`) return; // another run was picked meanwhile
      payload.stocks.forEach((row) => {
        row.difference = row.score - row.other_score;
        row.rank_change = row.other_rank - row.rank; // positive: ranked higher in this run
      });
      data = payload;
      dataKey = wanted;
    } catch (error) {
      status.textContent = error.message;
      return;
    }
    const mine = `#${data.run_id}`, other = `#${data.other_id}`;
    const label = { score: `${mine} Score`, otherScore: `${other} Score`, rank: `${mine} Rank`, otherRank: `${other} Rank`, answer: `${mine} Answer`, otherAnswer: `${other} Answer` };
    columns.forEach((column) => { if (label[column.key]) column.label = label[column.key]; });
    status.textContent = `Difference is ${mine} minus ${other}. Ranks are among the shared stocks.`;
    results.hidden = false;
    renderTiles();
    renderChart();
    renderTable();
  }

  select.addEventListener("change", () => {
    store(PICK_KEY, { ...(stored(PICK_KEY) || {}), [run.id]: Number(select.value) });
    page = 1;
    loadComparison();
  });
  search.addEventListener("input", () => { page = 1; renderTable(); });

  return {
    initialize: () => table.initialize(),
    // Called on every refresh of the run page; asks the server again only when scores were added.
    async load(nextRun) {
      run = nextRun;
      const counts = run.result_page?.counts_all || run.result_page?.counts;
      const key = `${run.id}|${counts?.ranking ?? ""}`;
      if (listed.key !== key) {
        try {
          const payload = await fetchJson(`/api/runs/${run.id}/compare`);
          listed = { key, runs: payload.runs };
        } catch (error) {
          status.textContent = error.message;
          return;
        }
        renderOptions();
      }
      if (!listed.runs.length) {
        results.hidden = true;
        status.textContent = "No other run has scored any of these stocks yet.";
        return;
      }
      await loadComparison();
    },
  };
}
