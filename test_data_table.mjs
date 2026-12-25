import test from 'node:test';
import assert from 'node:assert/strict';
import { reorderedColumns } from './data-table.js';

test('column moves preserve hidden columns and support both drop edges', () => {
  const order = ['a', 'hidden', 'b', 'c'];
  assert.deepEqual(reorderedColumns(order, 'a', 'c', true), ['hidden', 'b', 'c', 'a']);
  assert.deepEqual(reorderedColumns(order, 'c', 'a'), ['c', 'a', 'hidden', 'b']);
  assert.deepEqual(reorderedColumns(order, 'a', 'a'), order);
  assert.deepEqual(reorderedColumns(order, 'unknown', 'a'), order);
});

test('resized columns get fixed widths and unsized or hidden ones are left alone', async () => {
  const { columnWidthCss } = await import('./data-table.js');
  const css = columnWidthCss('table[data-resize-id="1"]', { company: 212.4, gone: 90, industry: 0 }, ['company', 'industry']);
  assert.match(css, /th\[data-table-column="company"\], table\[data-resize-id="1"\] td\[data-table-column="company"\] \{ box-sizing: border-box; width: 212px; min-width: 212px; max-width: 212px;/);
  assert.match(css, /td\[data-table-column="company"\] > \* \{ max-width: 100%; \}/);
  assert.match(css, /td\[data-table-column="company"\]:has\(> \.details-link, > button\) \{ text-overflow: clip; \}/);
  assert.doesNotMatch(css, /industry|gone/);
  assert.equal(columnWidthCss('t', {}, ['a']), '');
});

test('sorting handles text, numbers, empty cells and ties', async () => {
  const { sortedRows } = await import('./data-table.js');
  const rows = [{ id: 1, n: 5, t: 'beta' }, { id: 2, n: null, t: '' }, { id: 3, n: 40, t: 'Alpha' }, { id: 4, n: 5, t: 'gamma' }, { id: 5, n: 0, t: 'alpha 10' }];
  const ids = (key, direction) => sortedRows(rows, (row) => row[key], direction).map((row) => row.id);
  assert.deepEqual(ids('n', 'desc'), [3, 1, 4, 5, 2]);
  assert.deepEqual(ids('n', 'asc'), [5, 1, 4, 3, 2]);
  assert.deepEqual(ids('t', 'asc'), [3, 5, 1, 4, 2]);
  assert.deepEqual(ids('t', 'desc'), [4, 1, 5, 3, 2]);
  assert.deepEqual(rows.map((row) => row.id), [1, 2, 3, 4, 5]);
});

test('stock columns fill in only what a table lacks, all switched off', async () => {
  const { createStockColumns, priceNumber } = await import('./stock-columns.js');
  const inRun = createStockColumns({ existing: ['score', 'marketCap'], runId: () => 7 });
  const keys = inRun.columns.map((column) => column.key);
  assert.ok(!keys.includes('score') && !keys.includes('marketCap') && keys.includes('rank') && keys.includes('sec'));
  assert.ok(inRun.columns.every((column) => column.defaultVisible === false));
  const noRun = createStockColumns({ existing: ['score', 'rank'] }).columns;
  assert.deepEqual(noRun.slice(0, 3).map((column) => [column.key, column.label]),
    [['runRank', 'Run Rank'], ['runScore', 'Run Score'], ['runScorePercentile', 'Run Score Percentile']]);
  const queue = createStockColumns({ runColumns: false, runId: () => 7 }).columns.map((column) => column.key);
  assert.ok(queue.includes('price') && !queue.includes('cost'));
  const own = createStockColumns({ runId: () => 7, own: (row) => ({ price: row.price }) });
  assert.equal(own.value({ ticker: 'AAA', price: '$1,234.50' }, 'price'), 1234.5);
  assert.equal(priceNumber(''), null);
});

test('market cap ranges count stocks and weight, dropping only the empty ends', async () => {
  const { marketCapRanges } = await import('./market-cap-ranges.js');
  const holding = (market_cap_value, portfolio_weight) => ({ market_cap_value, portfolio_weight });
  const rows = marketCapRanges([holding(1e12, 50), holding(60e9, 30), holding(5e9, 10), holding(6e9, 10)]);
  assert.deepEqual(rows.map((row) => [row.label, row.stocks, row.stockPercent, row.weightPercent]), [
    ['$1 T and up', 1, 25, 50], ['$200 B – $1 T', 0, 0, 0], ['$50 B – $200 B', 1, 25, 30],
    ['$20 B – $50 B', 0, 0, 0], ['$10 B – $20 B', 0, 0, 0], ['$5 B – $10 B', 2, 50, 20]]);
  assert.deepEqual(marketCapRanges([holding(null, 100)]).map((row) => row.label), ['Unknown']);
  assert.deepEqual(marketCapRanges([]), []);
});
