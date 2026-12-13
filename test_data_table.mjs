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
