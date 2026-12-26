// Shared by every page: the app header (logo, section links, Light/Dark toggle) and the small
// formatting and fetch helpers the pages used to copy into each script.

const THEME_KEY = "ai-stock-scorer:theme";

// Header sections. On the home page these switch panels in place; elsewhere they link home.
export const SECTIONS = [
  ["set-run", "New Run", "setRunTab", "setRunPanel"],
  ["prompt", "Prompt", "promptTab", null, "/prompt.html"], // a page of its own, always a link
  ["runs", "Runs", "runsTab", "runsPanel"],
  ["starred-runs", "Starred", "starredRunsTab", "starredRunsPanel"],
  ["stock-lists", "Stock Lists", "stockListsTab", "stockListsPanel"],
  ["manual-rankings", "Manual Rankings", "manualRankingsTab", "manualRankingsPanel"],
  ["companies", "Companies", "companiesTab", "companiesPanel"],
  ["funds", "Funds", "fundsTab", null, "/funds.html"],
  ["confidence-scores", "Confidence", "confidenceScoresTab", "confidenceScoresPanel"],
];

export const LOGO_SVG =
  `<svg class="brand-mark" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="7" fill="#7048e8"/>` +
  `<path fill="#fff" d="M16 6l2.4 7.6L26 16l-7.6 2.4L16 26l-2.4-7.6L6 16l7.6-2.4z"/></svg>`;

function currentTheme() {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

function renderThemeButton(button) {
  const dark = currentTheme() === "dark";
  button.textContent = dark ? "☾ Dark" : "☀ Light";
  button.title = dark ? "Switch to light" : "Switch to dark";
}

/**
 * Puts the app header at the top of <body>.
 * tabs: true on the home page (buttons that app.js wires to its panels);
 * otherwise each section is a link to the home page, with `active` marked.
 */
export function mountHeader({ tabs = false, active = "" } = {}) {
  const header = document.createElement("header");
  header.className = "app-header";
  const items = SECTIONS.map(([key, label, tabId, panelId, page]) => {
    if (tabs && !page) {
      return `<button id="${tabId}" class="home-tab" type="button" role="tab" aria-selected="false" ` +
        `aria-controls="${panelId}" data-home-tab="${key}" tabindex="-1">${label}</button>`;
    }
    const current = key === active ? ` is-active" aria-current="page` : "";
    return `<a class="home-tab${current}" href="${page || `/#${key}`}">${label}</a>`;
  }).join("");
  header.innerHTML = `
    <a class="brand" href="/#runs" title="AI Stock Scorer">${LOGO_SVG}<span>AI Stock Scorer</span></a>
    <nav class="home-tabs" ${tabs ? `role="tablist"` : ""} aria-label="Stock scorer sections">${items}</nav>
    <button class="theme-toggle" type="button"></button>`;
  document.body.prepend(header);
  const themeButton = header.querySelector(".theme-toggle");
  renderThemeButton(themeButton);
  themeButton.addEventListener("click", () => {
    const next = currentTheme() === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem(THEME_KEY, next); } catch (error) { /* private mode */ }
    renderThemeButton(themeButton);
  });
  return header;
}

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

/** GET JSON without caching; one retry smooths over the server restarting itself. */
export async function fetchJson(url) {
  let lastError = null;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      const response = await fetch(url, { cache: "no-store" });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || `Could not load ${url}`);
      return payload;
    } catch (error) {
      lastError = error;
    }
  }
  throw lastError;
}

export function text(value, fallback = "--") {
  return value === undefined || value === null || value === "" ? fallback : String(value);
}

export function timeAgo(timestamp) {
  const seconds = Math.max(0, Date.now() / 1000 - timestamp);
  const units = [["year", 31536000], ["month", 2592000], ["day", 86400], ["hour", 3600], ["minute", 60]];
  for (const [unit, size] of units) {
    if (seconds >= size) {
      const count = Math.floor(seconds / size);
      return `${count} ${unit}${count === 1 ? "" : "s"} ago`;
    }
  }
  return "just now";
}

/** "Dec 6, 3:41 PM" from a Unix timestamp in seconds. */
export function formatDate(timestamp, { seconds = false, empty = "" } = {}) {
  if (!timestamp) return empty;
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    ...(seconds ? { second: "2-digit" } : {}),
  }).format(new Date(timestamp * 1000));
}

/** Dollars with only the precision that matters: $12.75, $0.096, 0.38¢. */
export function formatUsd(value, { empty = "--" } = {}) {
  const number = Number(value);
  if (value === null || value === undefined || value === "" || !Number.isFinite(number)) return empty;
  if (number === 0) return "$0";
  const size = Math.abs(number);
  if (size >= 100) return `$${number.toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
  if (size >= 1) return `$${number.toFixed(2)}`;
  if (size >= 0.01) return `$${number.toFixed(3)}`;
  const cents = number * 100;
  if (Math.abs(cents) < 0.001) return "<0.001¢";
  return `${Number(cents.toPrecision(2))}¢`;
}

// Stocks a run hides (delisted, or foreign listings labelled US) count neither as done nor in the total.
export function progressCounts(run) {
  const hidden = Number(run.hidden_count || 0);
  return {
    done: Math.max(0, Number(run.completed_count || 0) + Number(run.failed_count || 0) - hidden),
    total: Math.max(0, Number(run.company_count || 0) - hidden),
  };
}

export function progress(run) {
  const { done, total } = progressCounts(run);
  return `${done}/${total}`;
}

/** Same rule as the server's search: the query has to start a word ("ice" finds ICE, not "Services"). */
// Commas separate alternatives: "msft, amzn" finds either.
export function searchMatches(query, ...texts) {
  const terms = String(query ?? "").toLowerCase().split(",").map((term) => term.trim()).filter(Boolean);
  if (!terms.length) return true;
  const lowered = texts.map((text) => String(text ?? "").toLowerCase());
  return terms.some((term) => {
    const pattern = new RegExp(`(^|[^a-z0-9])${term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`);
    return lowered.some((text) => pattern.test(text));
  });
}

export function statusClass(status) {
  if (status === "completed") return "pill good";
  if (status === "failed") return "pill bad";
  if (status === "running") return "pill live";
  if (status === "waiting") return "pill wait";
  return "pill";
}

export function displayReasoningTrace(value) {
  if (value === undefined || value === null || value === "") return "";
  return typeof value === "string" ? value : JSON.stringify(value, null, 2);
}

// Reload the page when the server's files change. The stream is closed while the
// page sits in the back/forward cache, so Back shows the page instantly as it was.
export function watchForReload() {
  if (!("EventSource" in window)) return;
  let events = null;
  const open = () => {
    if (events) return;
    events = new EventSource("/events");
    events.addEventListener("reload", () => window.location.reload());
  };
  const close = () => {
    if (!events) return;
    events.close();
    events = null;
  };
  window.addEventListener("pagehide", close);
  window.addEventListener("pageshow", open);
  open();
}

// Go back to the ranking without reloading it when that is where we came from.
export function returnToRanking(url) {
  try {
    const previous = new URL(document.referrer);
    const target = new URL(url, window.location.origin);
    if (
      previous.origin === window.location.origin &&
      previous.pathname === target.pathname &&
      previous.searchParams.get("id") === target.searchParams.get("id") &&
      window.history.length > 1
    ) {
      window.history.back();
      return;
    }
  } catch (error) {}
  window.location.href = url;
}

// Industry tags from CompaniesMarketCap, most specific first.
export function industryCell(industry) {
  if (!industry) return "--";
  return `<span class="industry-cell">${escapeHtml(industry)}</span>`;
}

// What the company does (Muse Ember 1.1, 50 words or fewer), shown in full and wrapped.
/** Another local app on this machine, on the same host name the page was opened with
 * (localhost or the Tailscale name), so links work from any device. */
export function localAppUrl(port, path = "/") {
  return `${location.protocol}//${location.hostname}:${port}${path}`;
}

/** The SEC Lookup app (port 3010) opened on a ticker. */
export function secLookupUrl(ticker) {
  return localAppUrl(3010, `/#${encodeURIComponent(ticker || "")}`);
}

export function secLookupLink(ticker) {
  if (!ticker) return "--";
  return `<a class="details-link" href="${escapeHtml(secLookupUrl(ticker))}" target="_blank" rel="noopener" data-external-link title="Open ${escapeHtml(ticker)} in SEC Lookup">SEC</a>`;
}

export function descriptionCell(description) {
  if (!description) return "--";
  return `<span class="description-cell">${escapeHtml(description)}</span>`;
}
