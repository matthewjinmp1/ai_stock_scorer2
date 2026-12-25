import { escapeHtml } from "./common.js";

function uniqueKnownKeys(keys, knownKeys) {
  const valid = Array.isArray(keys)
    ? [...new Set(keys.filter((key) => knownKeys.includes(key)))]
    : [];
  return [...valid, ...knownKeys.filter((key) => !valid.includes(key))];
}

export function reorderedColumns(order, source, target, after = false) {
  if (source === target || !order.includes(source) || !order.includes(target)) return [...order];
  const next = order.filter(key => key !== source);
  next.splice(next.indexOf(target) + (after ? 1 : 0), 0, source);
  return next;
}

// CSS that holds resized columns at their dragged widths, header and cells alike. Content
// wraps or is clipped to fit.
export function columnWidthCss(tableSelector, widths, keys) {
  return keys
    .filter((key) => Number(widths?.[key]) > 0)
    .map((key) => {
      const width = Math.round(Number(widths[key]));
      const cells = `${tableSelector} th[data-table-column="${key}"], ${tableSelector} td[data-table-column="${key}"]`;
      return `${cells} { box-sizing: border-box; width: ${width}px; min-width: ${width}px; max-width: ${width}px; overflow: hidden; text-overflow: ellipsis; }\n`
        + `${tableSelector} td[data-table-column="${key}"] > * { max-width: 100%; }\n`
        // A button or link cell may run a little into the cell's padding when narrowed;
        // it is still fully visible, so no "..." there (dots only mean cut-off text).
        + `${tableSelector} td[data-table-column="${key}"]:has(> .details-link, > button) { text-overflow: clip; }`;
    })
    .join("\n");
}

const isEmpty = (value) => value === null || value === undefined || value === "" || Number.isNaN(value);

// Rows ordered by valueOf(row): text alphabetically, everything else by size. Empty cells stay
// at the bottom either way, and equal rows keep the order they came in.
export function sortedRows(rows, valueOf, direction) {
  const sign = direction === "asc" ? 1 : -1;
  return rows
    .map((row) => ({ row, value: valueOf(row) }))
    .sort((left, right) => {
      const a = left.value, b = right.value;
      if (isEmpty(a) || isEmpty(b)) return isEmpty(a) - isEmpty(b);
      return sign * (typeof a === "string" || typeof b === "string"
        ? String(a).localeCompare(String(b), undefined, { sensitivity: "base", numeric: true })
        : a - b);
    })
    .map(({ row }) => row);
}

const MIN_COLUMN_WIDTH = 40;
const SEARCHABLE_COLUMNS = 13; // a Columns menu this long gets a search box
let resizableTables = 0;

function bindColumnDrag(headRow, move) {
  let source = null;
  let suppressClickUntil = 0;
  const clear = () => {
    source = null;
    headRow.querySelectorAll(".column-drop-before, .column-drop-after").forEach(cell =>
      cell.classList.remove("column-drop-before", "column-drop-after"));
  };
  headRow.addEventListener("dragstart", event => {
    const cell = event.target.closest("th[data-table-column]");
    if (document.body.classList.contains("is-resizing-column")) { event.preventDefault(); return; }
    if (!cell) return;
    source = cell.dataset.tableColumn;
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", source);
  });
  headRow.addEventListener("dragover", event => {
    const cell = event.target.closest("th[data-table-column]");
    if (!source || !cell) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    headRow.querySelectorAll(".column-drop-before, .column-drop-after").forEach(item =>
      item.classList.remove("column-drop-before", "column-drop-after"));
    const rect = cell.getBoundingClientRect();
    cell.classList.add(event.clientX > rect.left + rect.width / 2 ? "column-drop-after" : "column-drop-before");
  });
  headRow.addEventListener("drop", event => {
    const cell = event.target.closest("th[data-table-column]");
    if (!source || !cell) return;
    event.preventDefault();
    const rect = cell.getBoundingClientRect();
    const key = source;
    clear();
    suppressClickUntil = Date.now() + 300;
    move(key, cell.dataset.tableColumn, event.clientX > rect.left + rect.width / 2);
  });
  headRow.addEventListener("dragend", () => { suppressClickUntil = Date.now() + 300; clear(); });
  headRow.addEventListener("click", event => {
    if (Date.now() < suppressClickUntil) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);
}

// Sorting: give a column `sort` (row => value) and the table sorts itself and remembers the
// choice. A page that sorts elsewhere (e.g. on the server, across pages) passes `onSort` and
// gives its columns a `sortKey` instead.
export class DataTable {
  constructor({
    table,
    body,
    columns,
    selector = null,
    selectorOptions = null,
    resetColumnsButton = null,
    resetOrderButton = null,
    storageKey = null,
    orderStorageKey = null,
    widthStorageKey = null,
    loadPreferences = null,
    savePreferences = null,
    onSort = null,
    defaultSort = null,
    onRowClick = null,
    statusElement = null,
    rowDetail = null,
  }) {
    this.table = table;
    this.body = body || table?.querySelector("tbody");
    this.headRow = table?.querySelector("thead tr");
    this.columns = columns;
    this.columnMap = new Map(columns.map((column) => [column.key, column]));
    this.selector = selector;
    this.selectorOptions = selectorOptions;
    this.resetColumnsButton = resetColumnsButton;
    this.resetOrderButton = resetOrderButton;
    this.storageKey = storageKey;
    this.orderStorageKey = orderStorageKey || `table-order:${location.pathname}:${this.body?.id || table.id}`;
    // Column widths set by dragging a header's right edge, saved per table (and view).
    this.widthStorageKey = widthStorageKey || `table-widths:${location.pathname}:${this.body?.id || table?.id || table?.className}`;
    this.widthState = new Map();
    this.sortStorageKey = `table-sort:${location.pathname}:${this.body?.id || table?.id || table?.className}`;
    if (table) {
      resizableTables += 1;
      table.dataset.resizeId = String(resizableTables);
      this.widthStyle = document.createElement("style");
      document.head.append(this.widthStyle);
    }
    this.loadPreferences = loadPreferences;
    this.savePreferences = savePreferences;
    this.onSort = onSort;
    this.onRowClick = onRowClick;
    this.statusElement = statusElement;
    // Optional (row, index) => HTML shown in a full-width row right below that row, or null.
    this.rowDetail = rowDetail;
    // Set by stock-columns.js: called with the showing columns after every draw.
    this.onRender = null;
    this.scope = "default";
    this.context = {};
    this.rows = [];
    this.givenRows = [];
    this.emptyMessage = "No rows.";
    this.sortState = onSort ? null : this.readSort() || defaultSort;
    this.preferenceState = new Map();
    this.saveTimers = new Map();
    this.bindEvents();
  }

  allKeys() {
    return this.columns.map((column) => column.key);
  }

  defaultVisibleKeys() {
    return this.columns
      .filter((column) => column.defaultVisible !== false)
      .map((column) => column.key);
  }

  storageName(base, scope = this.scope) {
    if (!base) return null;
    if (typeof base === "function") return base(scope);
    return scope === "default" ? base : `${base}:${scope}`;
  }

  readLocalState(scope) {
    const allKeys = this.allKeys();
    let visible = this.defaultVisibleKeys();
    let order = [...allKeys];
    try {
      const stored = JSON.parse(localStorage.getItem(this.storageName(this.storageKey, scope)));
      const valid = Array.isArray(stored) ? stored.filter((key) => allKeys.includes(key)) : [];
      if (valid.length) {
        // A column added since the saved order was written starts visible.
        const savedOrder = JSON.parse(localStorage.getItem(this.storageName(this.orderStorageKey, scope)));
        const added = Array.isArray(savedOrder) ? visible.filter((key) => !savedOrder.includes(key)) : [];
        visible = [...valid, ...added];
      }
    } catch (_error) {
      // Defaults remain available when storage is blocked or malformed.
    }
    try {
      order = uniqueKnownKeys(
        JSON.parse(localStorage.getItem(this.storageName(this.orderStorageKey, scope))),
        allKeys
      );
    } catch (_error) {
      // Defaults remain available when storage is blocked or malformed.
    }
    return { visible: new Set(visible), order };
  }

  state(scope = this.scope) {
    if (!this.preferenceState.has(scope)) {
      this.preferenceState.set(scope, this.readLocalState(scope));
    }
    return this.preferenceState.get(scope);
  }

  availableColumns() {
    return this.columns.filter(
      (column) => !column.available || column.available(this.context, this.scope)
    );
  }

  visibleColumns() {
    const state = this.state();
    const availableColumns = this.availableColumns();
    const available = new Set(availableColumns.map((column) => column.key));
    return state.order
      .filter(key => available.has(key) && (state.visible.has(key) || this.columnMap.get(key).pinned))
      .map(key => this.columnMap.get(key));
  }

  configurableColumns() {
    const available = new Set(this.availableColumns().map((column) => column.key));
    return this.state().order
      .filter((key) => available.has(key))
      .map((key) => this.columnMap.get(key))
      .filter((column) => column.configurable !== false);
  }

  async initialize(scope = "default", context = {}) {
    this.scope = scope;
    this.context = context;
    const state = this.state(scope);
    if (this.loadPreferences) {
      try {
        const saved = await this.loadPreferences(scope);
        const allKeys = this.allKeys();
        const visible = Array.isArray(saved?.columns)
          ? saved.columns.filter((key) => allKeys.includes(key))
          : [];
        if (visible.length) state.visible = new Set(visible);
        if (Array.isArray(saved?.order)) state.order = uniqueKnownKeys(saved.order, allKeys);
        this.saveLocalState(scope);
      } catch (_error) {
        // Local preferences remain the fallback when the server is unavailable.
      }
    }
    this.render();
    return this;
  }

  async setScope(scope, context = this.context) {
    this.scope = scope;
    this.context = context;
    if (!this.preferenceState.has(scope)) await this.initialize(scope, context);
    else this.render();
  }

  setContext(context) {
    this.context = context;
    this.render();
  }

  readSort() {
    try {
      const saved = JSON.parse(localStorage.getItem(this.sortStorageKey));
      if (this.columnMap.get(saved?.key)?.sort && ["asc", "desc"].includes(saved.direction)) return saved;
    } catch (_error) {
      // The default order remains.
    }
    return null;
  }

  sortRows() {
    const column = this.onSort ? null : this.columnMap.get(this.sortState?.key);
    this.rows = column?.sort ? sortedRows(this.givenRows, column.sort, this.sortState.direction) : this.givenRows;
  }

  // First click: text A to Z, numbers biggest first (or the column's own sortFirst).
  // Clicking again only flips the direction.
  sortBy(key) {
    const column = this.columnMap.get(key);
    if (this.sortState?.key === key) {
      this.sortState = { key, direction: this.sortState.direction === "asc" ? "desc" : "asc" };
    } else {
      const sample = this.givenRows.map(column.sort).find((value) => !isEmpty(value));
      this.sortState = { key, direction: column.sortFirst || (typeof sample === "string" ? "asc" : "desc") };
    }
    try { localStorage.setItem(this.sortStorageKey, JSON.stringify(this.sortState)); } catch (_error) { /* this page only */ }
    this.sortRows();
    this.render();
  }

  setSortState(sortState) {
    this.sortState = sortState;
    this.renderHeader();
  }

  setRows(rows, { emptyMessage = "No rows." } = {}) {
    this.givenRows = Array.isArray(rows) ? rows : [];
    this.sortRows();
    this.emptyMessage = emptyMessage;
    this.render();
  }

  setLoading(message = "Loading...") {
    this.rows = this.givenRows = [];
    this.emptyMessage = message;
    this.render();
  }

  widths(scope = this.scope) {
    if (!this.widthState.has(scope)) {
      let saved = null;
      try {
        saved = JSON.parse(localStorage.getItem(this.storageName(this.widthStorageKey, scope)));
      } catch (_error) {
        // No saved widths: columns size themselves.
      }
      this.widthState.set(scope, saved && typeof saved === "object" && !Array.isArray(saved) ? saved : {});
    }
    return this.widthState.get(scope);
  }

  saveWidths() {
    const widths = this.widths();
    const name = this.storageName(this.widthStorageKey);
    try {
      if (Object.keys(widths).length) localStorage.setItem(name, JSON.stringify(widths));
      else localStorage.removeItem(name);
    } catch (_error) {
      // Widths still apply on this page.
    }
  }

  applyWidths() {
    if (!this.widthStyle) return;
    const css = columnWidthCss(
      `table[data-resize-id="${this.table.dataset.resizeId}"]`,
      this.widths(),
      this.visibleColumns().map((column) => column.key)
    );
    if (this.widthStyle.textContent !== css) this.widthStyle.textContent = css;
  }

  startResize(grip, event) {
    const cell = grip.closest("th");
    const key = grip.dataset.tableResize;
    const start = { x: event.clientX, width: cell.getBoundingClientRect().width };
    grip.classList.add("is-active");
    document.body.classList.add("is-resizing-column");
    const move = (moveEvent) => {
      this.widths()[key] = Math.max(MIN_COLUMN_WIDTH, Math.round(start.width + moveEvent.clientX - start.x));
      this.applyWidths();
    };
    const end = () => {
      document.removeEventListener("mousemove", move);
      document.removeEventListener("mouseup", end);
      grip.classList.remove("is-active");
      document.body.classList.remove("is-resizing-column");
      this.resizeEndedAt = Date.now();
      this.saveWidths();
    };
    document.addEventListener("mousemove", move);
    document.addEventListener("mouseup", end);
  }

  render() {
    this.renderHeader();
    this.applyWidths();
    this.renderBody();
    this.renderSelector();
    this.onRender?.(this.visibleColumns());
  }

  renderHeader() {
    if (!this.headRow) return;
    const html = this.visibleColumns()
      .map((column) => {
        const sortKey = this.onSort ? column.sortKey : column.sort && column.key;
        const active = sortKey && this.sortState?.key === sortKey;
        const ariaSort = active
          ? this.sortState.direction === "asc" ? "ascending" : "descending"
          : "none";
        const label = escapeHtml(column.label);
        const content = sortKey
          ? `<button class="sort-button${active ? " is-active" : ""}" type="button" data-table-sort="${escapeHtml(sortKey)}">${label}</button>`
          : label;
        const grip = `<span class="column-resize-grip" data-table-resize="${escapeHtml(column.key)}" title="Drag to resize; double-click to reset" aria-hidden="true"></span>`;
        return `<th draggable="true" title="Drag to rearrange columns" data-table-column="${escapeHtml(column.key)}"${sortKey ? ` aria-sort="${ariaSort}"` : ""}${column.headerClass ? ` class="${escapeHtml(column.headerClass)}"` : ""}>${content}${grip}</th>`;
      })
      .join("");
    // Rebuilding an unchanged header (every refresh) would swallow a click in progress.
    if (html === this.headerHtml && this.headRow.childElementCount) return;
    this.headerHtml = html;
    this.headRow.innerHTML = html;
  }

  renderBody() {
    if (!this.body) return;
    const columns = this.visibleColumns();
    if (!this.rows.length) {
      this.body.innerHTML = `<tr><td data-empty-results colspan="${Math.max(1, columns.length)}">${escapeHtml(this.emptyMessage)}</td></tr>`;
      return;
    }
    this.body.innerHTML = this.rows
      .map((row, index) => {
        const rowClass = typeof this.context.rowClass === "function"
          ? this.context.rowClass(row, index)
          : this.context.rowClass || "";
        const attrs = typeof this.context.rowAttributes === "function"
          ? this.context.rowAttributes(row, index)
          : "";
        const cells = columns.map((column) => {
          const rendered = column.render ? column.render(row, index, this.context) : row[column.key];
          const cellClass = typeof column.cellClass === "function"
            ? column.cellClass(row, index, this.context)
            : column.cellClass || "";
          return `<td data-label="${escapeHtml(column.label)}" data-table-column="${escapeHtml(column.key)}"${cellClass ? ` class="${escapeHtml(cellClass)}"` : ""}>${rendered ?? ""}</td>`;
        }).join("");
        const detail = this.rowDetail ? this.rowDetail(row, index, this.context) : null;
        return `<tr${rowClass ? ` class="${escapeHtml(rowClass)}"` : ""}${attrs ? ` ${attrs}` : ""}>${cells}</tr>`
          + (detail ? `<tr class="row-detail"><td colspan="${columns.length}">${detail}</td></tr>` : "");
      })
      .join("");
  }

  renderSelector() {
    if (!this.selectorOptions) return;
    const state = this.state();
    const columns = this.configurableColumns();
    this.selectorOptions.innerHTML = columns.map((column, index) => `
      <div class="column-selector-row">
        <label><input type="checkbox" data-table-column-toggle="${escapeHtml(column.key)}" ${state.visible.has(column.key) ? "checked" : ""} /> ${escapeHtml(column.label)}</label>
        <div class="column-order-controls">
          <button class="column-order-button" type="button" data-table-move-column="${escapeHtml(column.key)}" data-table-move-direction="-1" title="Move earlier" aria-label="Move ${escapeHtml(column.label)} earlier" ${index === 0 ? "disabled" : ""}>↑</button>
          <button class="column-order-button" type="button" data-table-move-column="${escapeHtml(column.key)}" data-table-move-direction="1" title="Move later" aria-label="Move ${escapeHtml(column.label)} later" ${index === columns.length - 1 ? "disabled" : ""}>↓</button>
        </div>
      </div>`).join("");
    this.filterSelector(columns.length);
  }

  filterSelector(count) {
    if (!this.selectorSearch) {
      if (count < SEARCHABLE_COLUMNS) return;
      this.selectorSearch = document.createElement("input");
      Object.assign(this.selectorSearch, { type: "search", placeholder: "Find a column", className: "column-selector-search", autocomplete: "off" });
      this.selectorSearch.setAttribute("aria-label", "Find a column");
      this.selectorSearch.addEventListener("input", () => this.filterSelector(SEARCHABLE_COLUMNS));
      this.selectorOptions.before(this.selectorSearch);
    }
    const query = this.selectorSearch.value.trim().toLowerCase();
    for (const row of this.selectorOptions.children) row.hidden = !row.textContent.toLowerCase().includes(query);
  }

  saveLocalState(scope = this.scope) {
    const state = this.state(scope);
    try {
      if (this.storageKey) localStorage.setItem(this.storageName(this.storageKey, scope), JSON.stringify([...state.visible]));
      localStorage.setItem(this.storageName(this.orderStorageKey, scope), JSON.stringify(state.order));
    } catch (_error) {
      // In-memory preferences still work for this page.
    }
  }

  persistState() {
    const scope = this.scope;
    const state = this.state(scope);
    this.saveLocalState(scope);
    if (!this.savePreferences) return;
    if (this.saveTimers.has(scope)) clearTimeout(this.saveTimers.get(scope));
    this.saveTimers.set(scope, setTimeout(() => {
      const configurableKeys = new Set(
        this.columns.filter((column) => column.configurable !== false).map((column) => column.key)
      );
      this.savePreferences(scope, {
        columns: [...state.visible].filter((key) => configurableKeys.has(key)),
        order: state.order,
      })
        .catch(() => {});
    }, 200));
  }

  toggleColumn(key, checked) {
    const state = this.state();
    if (checked) state.visible.add(key);
    else state.visible.delete(key);
    const visibleConfigurable = this.configurableColumns().filter((column) => state.visible.has(column.key));
    if (!visibleConfigurable.length) {
      state.visible.add(key);
      if (this.statusElement) this.statusElement.textContent = "Keep at least one table column visible.";
    }
    this.persistState();
    this.render();
  }

  moveColumn(key, direction) {
    const state = this.state();
    const movable = this.configurableColumns().map((column) => column.key);
    const index = movable.indexOf(key);
    const neighbor = movable[index + direction];
    if (index < 0 || !neighbor) return;
    const sourceIndex = state.order.indexOf(key);
    const targetIndex = state.order.indexOf(neighbor);
    [state.order[sourceIndex], state.order[targetIndex]] = [state.order[targetIndex], state.order[sourceIndex]];
    this.persistState();
    this.render();
  }

  resetColumns() {
    this.state().visible = new Set(this.defaultVisibleKeys());
    this.persistState();
    this.render();
  }

  resetOrder() {
    this.state().order = this.allKeys();
    this.persistState();
    this.render();
  }

  bindEvents() {
    if (this.headRow) bindColumnDrag(this.headRow, (source, target, after) => {
      this.state().order = reorderedColumns(this.state().order, source, target, after);
      this.persistState();
      this.render();
    });
    this.headRow?.addEventListener("mousedown", (event) => {
      const grip = event.target.closest("[data-table-resize]");
      if (!grip || event.button !== 0) return;
      event.preventDefault(); // no text selection, and the header is not picked up for a move
      this.startResize(grip, event);
    });
    this.headRow?.addEventListener("dblclick", (event) => {
      const grip = event.target.closest("[data-table-resize]");
      if (!grip) return;
      delete this.widths()[grip.dataset.tableResize];
      this.saveWidths();
      this.applyWidths();
    });
    this.headRow?.addEventListener("click", (event) => {
      if (event.target.closest("[data-table-resize]") || Date.now() - (this.resizeEndedAt || 0) < 300) return;
      const button = event.target.closest("[data-table-sort]");
      if (button) (this.onSort || ((key) => this.sortBy(key)))(button.dataset.tableSort);
    });
    this.body?.addEventListener("click", (event) => {
      if (!this.onRowClick || event.target.closest("button, a, input, select, textarea")) return;
      const row = event.target.closest("tr");
      if (!row || row.classList.contains("row-detail")) return;
      const index = [...this.body.children].filter((tr) => !tr.classList.contains("row-detail")).indexOf(row);
      if (index >= 0 && this.rows[index]) this.onRowClick(this.rows[index], event);
    });
    this.selector?.addEventListener("change", (event) => {
      const input = event.target.closest("[data-table-column-toggle]");
      if (input) this.toggleColumn(input.dataset.tableColumnToggle, input.checked);
    });
    this.selector?.addEventListener("click", (event) => {
      const button = event.target.closest("[data-table-move-column]");
      if (button) this.moveColumn(button.dataset.tableMoveColumn, Number(button.dataset.tableMoveDirection));
    });
    this.resetColumnsButton?.addEventListener("click", () => this.resetColumns());
    this.resetOrderButton?.addEventListener("click", () => this.resetOrder());
    document.addEventListener("click", (event) => {
      if (this.selector?.open && !this.selector.contains(event.target)) this.selector.open = false;
    });
  }
}

export function bindTablePagination({ previousButton, nextButton, statusElement, onPageChange }) {
  let page = 1;
  let totalPages = 1;
  previousButton?.addEventListener("click", () => {
    if (page > 1) onPageChange(page - 1);
  });
  nextButton?.addEventListener("click", () => {
    if (page < totalPages) onPageChange(page + 1);
  });
  return ({ page: nextPage = 1, totalPages: nextTotalPages = 1, label = null } = {}) => {
    page = nextPage;
    totalPages = Math.max(1, nextTotalPages);
    if (previousButton) previousButton.disabled = page <= 1;
    if (nextButton) nextButton.disabled = page >= totalPages;
    if (statusElement) statusElement.textContent = label || `Page ${page.toLocaleString()} of ${totalPages.toLocaleString()}`;
  };
}
