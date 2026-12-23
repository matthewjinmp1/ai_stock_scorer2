// Fund scores by quarter, drawn as SVG. ScoreHistoryChart knows nothing about funds: it gets lines
// ({ id, name, points: [{ quarter, score }], color, width, faint }) and the quarters to show.
const NS = "http://www.w3.org/2000/svg";
const quarterNumber = (quarter) => Number(quarter.slice(0, 4)) * 4 + Number(quarter.slice(6)) - 1;
const quarterName = (number) => `${Math.floor(number / 4)}-Q${number % 4 + 1}`;
export const quarterLabel = (quarter) => `Q${quarter.slice(6)} ${quarter.slice(0, 4)}`;

// Every quarter from the first to the last, so a missing one shows as a gap.
export function quartersBetween(first, last) {
  const quarters = [];
  for (let number = quarterNumber(first); number <= quarterNumber(last); number += 1) quarters.push(quarterName(number));
  return quarters;
}

function element(name, attributes, parent) {
  const node = document.createElementNS(NS, name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  parent?.append(node);
  return node;
}

export class ScoreHistoryChart {
  // tooltip(quarter, nearestLine) returns the tooltip's HTML; onPick(line) runs when a line is clicked.
  constructor({ container, tooltip, onPick }) {
    Object.assign(this, { container, tooltip, onPick });
    container.classList.add("history-chart");
    this.svg = element("svg", { role: "img", tabindex: "0" }, container);
    this.tip = document.createElement("div");
    this.tip.className = "history-tip";
    this.tip.hidden = true;
    container.append(this.tip);
    this.svg.addEventListener("pointermove", (event) => this.point(event));
    this.svg.addEventListener("pointerdown", (event) => this.point(event));
    this.svg.addEventListener("pointerleave", () => this.clear());
    this.svg.addEventListener("blur", () => this.clear());
    this.svg.addEventListener("click", () => { if (this.nearest && this.onPick) this.onPick(this.nearest); });
    this.svg.addEventListener("keydown", (event) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
      if (!step || !this.quarters?.length) return;
      event.preventDefault();
      const next = (this.index ?? this.quarters.length) + step;
      this.show(Math.max(0, Math.min(this.quarters.length - 1, next)), null);
    });
    new ResizeObserver(() => { if (this.lines && container.clientWidth !== this.width) this.draw(this.lines, this.quarters, this.label); }).observe(container);
  }

  draw(lines, quarters, label) {
    Object.assign(this, { lines, quarters, label, index: null, nearest: null });
    this.tip.hidden = true;
    this.svg.replaceChildren();
    this.width = this.container.clientWidth;
    if (!this.width) return; // hidden tab: the resize observer draws it once it shows
    const width = this.width, height = width < 600 ? 320 : 430;
    this.box = { left: 34, right: width - 44, top: 14, bottom: height - 28 };
    const { left, right, top, bottom } = this.box;
    this.svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    this.svg.setAttribute("height", height);
    this.svg.setAttribute("aria-label", label);

    const scores = lines.flatMap((line) => line.points.map((point) => point.score));
    const step = Math.max(...scores) - Math.min(...scores) > 30 ? 10 : 5;
    const low = Math.floor(Math.min(...scores) / step) * step;
    const high = Math.max(low + step, Math.ceil(Math.max(...scores) / step) * step);
    this.x = (index) => left + (quarters.length > 1 ? index / (quarters.length - 1) : 0.5) * (right - left);
    this.y = (score) => bottom - (score - low) / (high - low) * (bottom - top);
    for (let score = low; score <= high; score += step) {
      element("line", { x1: left, x2: right, y1: this.y(score), y2: this.y(score), class: "history-grid" }, this.svg);
      element("text", { x: left - 8, y: this.y(score) + 4, "text-anchor": "end" }, this.svg).textContent = score;
    }
    const years = quarters.map((quarter, index) => ({ year: quarter.slice(0, 4), first: quarter.endsWith("Q1"), index })).filter((q) => q.first);
    const every = Math.ceil(years.length / Math.max(2, Math.floor((right - left) / 64)));
    years.filter((_year, index) => index % every === 0).forEach(({ year, index }) => {
      element("text", { x: this.x(index), y: bottom + 20, "text-anchor": "middle" }, this.svg).textContent = year;
    });

    const position = new Map(quarters.map((quarter, index) => [quarter, index]));
    this.at = new Map();
    for (const line of [...lines].sort((a, b) => (b.faint ? 1 : 0) - (a.faint ? 1 : 0))) {
      const points = line.points.filter((point) => position.has(point.quarter)).map((point) => ({ ...point, index: position.get(point.quarter) }));
      this.at.set(line, new Map(points.map((point) => [point.index, point.score])));
      const path = points.map((point, index) =>
        `${index && points[index - 1].index === point.index - 1 ? "L" : "M"}${this.x(point.index).toFixed(1)} ${this.y(point.score).toFixed(1)}`).join("");
      line.path = element("path", { d: path, class: `history-line${line.faint ? " faint" : ""}`, style: line.color ? `stroke:${line.color};stroke-width:${line.width || 2}` : "" }, this.svg);
      // A quarter with neither neighbour would draw nothing.
      points.filter((point, index) => points[index - 1]?.index !== point.index - 1 && points[index + 1]?.index !== point.index + 1)
        .forEach((point) => element("circle", { cx: this.x(point.index), cy: this.y(point.score), r: line.faint ? 1 : 2.5, class: "history-dot", style: line.color ? `fill:${line.color}` : "" }, this.svg));
    }
    this.labelEnds();
    this.cross = element("line", { y1: top, y2: bottom, class: "history-cross", visibility: "hidden" }, this.svg);
    this.marks = element("g", {}, this.svg);
  }

  // The latest score beside each coloured line that reaches the right edge, nudged apart.
  labelEnds() {
    const last = this.quarters.length - 1;
    const ends = this.lines.filter((line) => !line.faint && this.at.get(line).has(last))
      .map((line) => ({ line, score: this.at.get(line).get(last) })).sort((a, b) => b.score - a.score);
    let floor = 0;
    for (const { line, score } of ends) {
      const y = Math.max(this.y(score) + 4, floor);
      floor = y + 14;
      element("circle", { cx: this.x(last), cy: this.y(score), r: 3, class: "history-dot", style: `fill:${line.color}` }, this.svg);
      element("text", { x: this.x(last) + 8, y, class: "history-end" }, this.svg).textContent = score.toFixed(1);
    }
  }

  point(event) {
    if (!this.lines?.length || !this.quarters.length || !this.x) return;
    const bounds = this.svg.getBoundingClientRect();
    const x = event.clientX - bounds.left, y = event.clientY - bounds.top;
    const { left, right } = this.box;
    const index = Math.round(Math.max(0, Math.min(1, (x - left) / (right - left))) * (this.quarters.length - 1));
    let nearest = null, distance = 24;
    for (const line of this.lines) {
      const score = this.at.get(line).get(index);
      if (score === undefined) continue;
      const away = Math.abs(this.y(score) - y);
      if (away < distance) { nearest = line; distance = away; }
    }
    this.show(index, nearest);
  }

  show(index, nearest) {
    if (this.nearest !== nearest) {
      this.nearest?.path.classList.remove("near");
      nearest?.path.classList.add("near");
    }
    Object.assign(this, { index, nearest });
    this.svg.style.cursor = nearest && this.onPick ? "pointer" : "";
    const x = this.x(index);
    this.cross.setAttribute("x1", x);
    this.cross.setAttribute("x2", x);
    this.cross.setAttribute("visibility", "visible");
    this.marks.replaceChildren();
    for (const line of this.lines) {
      const score = this.at.get(line).get(index);
      if (score === undefined || (line.faint && line !== nearest)) continue;
      element("circle", { cx: x, cy: this.y(score), r: 4, class: "history-mark", style: line.color ? `fill:${line.color}` : "" }, this.marks);
    }
    this.tip.innerHTML = this.tooltip(this.quarters[index], nearest);
    this.tip.hidden = false;
    const tipWidth = this.tip.offsetWidth;
    this.tip.style.left = `${Math.max(0, x + 14 + tipWidth > this.width ? x - 14 - tipWidth : x + 14)}px`;
    this.tip.style.top = "14px";
  }

  clear() {
    this.nearest?.path.classList.remove("near");
    Object.assign(this, { index: null, nearest: null });
    this.tip.hidden = true;
    this.cross?.setAttribute("visibility", "hidden");
    this.marks?.replaceChildren();
  }
}
