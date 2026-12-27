import test from 'node:test';
import assert from 'node:assert/strict';
import { explainedByGroup, industryRows } from './run-industries.js';

const point = (ticker, score, sector, market_cap = 1, percentile = 50) => ({ ticker, score, sector, market_cap, percentile });

test('each group gets its own averages, compared with the whole run', () => {
  const rows = industryRows([point('A', 80, 'Tech', 3, 100), point('B', 60, 'Tech', 1, 60), point('C', 40, 'Energy', 4, 0), point('D', 20, '', 0, 10)], 'sector');
  const tech = rows.find((row) => row.name === 'Tech');
  assert.equal(tech.average, 70);
  assert.equal(tech.versusRun, 20);
  assert.equal(tech.weighted, 75);
  assert.equal(tech.capShare, 50);
  assert.equal(tech.top25, 50);
  assert.deepEqual([tech.best.ticker, tech.worst.ticker, tech.median], ['A', 'B', 70]);
  assert.equal(rows.find((row) => row.name === 'Not classified').weighted, null);
});

test('explained share is all, or none, of the differences', () => {
  const split = [point('A', 80, 'X'), point('B', 80, 'X'), point('C', 20, 'Y'), point('D', 20, 'Y')];
  assert.equal(explainedByGroup(industryRows(split, 'sector')), 100);
  const mixed = [point('A', 80, 'X'), point('B', 20, 'X'), point('C', 80, 'Y'), point('D', 20, 'Y')];
  assert.equal(explainedByGroup(industryRows(mixed, 'sector')), 0);
  assert.equal(explainedByGroup(industryRows([point('A', 1, 'X')], 'sector')), null);
});
