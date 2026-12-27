import test from 'node:test';
import assert from 'node:assert/strict';
import { portfolioIndustryRows } from './portfolio-industries.js';

const points = [
  { ticker: 'A', market_cap: 60, sector: 'Tech', industry: 'Chips' }, { ticker: 'B', market_cap: 20, sector: 'Tech', industry: 'Software' },
  { ticker: 'C', market_cap: 20, sector: 'Energy', industry: 'Oil' }, { ticker: 'SMALL', market_cap: 1, sector: 'Utilities', industry: 'Power' },
];
const held = (ticker, portfolio_weight, score) => ({ ticker, company_name: ticker, portfolio_weight, score });

test('weights are compared with the companies the portfolio was picked from', () => {
  const rows = portfolioIndustryRows([held('A', 25, 80), held('B', 75, 60)], points, 3, 'sector');
  assert.deepEqual(rows.map((row) => row.name), ['Tech', 'Energy']); // the fourth company was outside the top 3
  const [tech, energy] = rows;
  assert.deepEqual([tech.weight, tech.marketWeight, tech.difference, tech.count, tech.available], [100, 80, 20, 2, 2]);
  assert.deepEqual([tech.average, tech.weighted, tech.stocks[0].ticker], [70, 65, 'B']);
  assert.deepEqual([energy.weight, energy.count, energy.available, energy.weighted], [0, 0, 1, null]);
});

test('a holding without an industry is still counted', () => {
  const rows = portfolioIndustryRows([held('A', 1, 80), held('NEW', 1, 50)], points, 3, 'industry');
  assert.equal(rows.find((row) => row.name === 'Not classified').weight, 50);
  assert.equal(rows.find((row) => row.name === 'Chips').sector, 'Tech');
});
