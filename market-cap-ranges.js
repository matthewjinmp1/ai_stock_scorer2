// How a portfolio is spread across company sizes: the share of its stocks, and of its weight,
// in each market cap range.
const RANGES = [
  [1e12, "$1 T and up"], [200e9, "$200 B – $1 T"], [50e9, "$50 B – $200 B"], [20e9, "$20 B – $50 B"],
  [10e9, "$10 B – $20 B"], [5e9, "$5 B – $10 B"], [2e9, "$2 B – $5 B"], [0, "Under $2 B"],
];

/** Largest range first. Empty ranges are kept between filled ones, dropped at either end. */
export function marketCapRanges(holdings) {
  const rows = [...RANGES.map(([floor, label]) => ({ floor, label })), { floor: -1, label: "Unknown" }]
    .map((range) => ({ ...range, stocks: 0, weight: 0 }));
  for (const holding of holdings) {
    const cap = Number(holding.market_cap_value);
    const row = cap > 0 ? rows.find((range) => cap >= range.floor) : rows.at(-1);
    row.stocks += 1;
    row.weight += Number(holding.portfolio_weight) || 0;
  }
  const totalWeight = rows.reduce((sum, row) => sum + row.weight, 0);
  for (const row of rows) {
    row.stockPercent = holdings.length ? row.stocks / holdings.length * 100 : 0;
    row.weightPercent = totalWeight ? row.weight / totalWeight * 100 : 0;
  }
  const known = rows.slice(0, -1), filled = known.map((row) => row.stocks > 0);
  const shown = known.slice(Math.max(filled.indexOf(true), 0), filled.lastIndexOf(true) + 1);
  return rows.at(-1).stocks ? [...shown, rows.at(-1)] : shown;
}
