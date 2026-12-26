import test from 'node:test';
import assert from 'node:assert/strict';
import { wordDiff } from './prompt-diff.js';

const text = (parts, dropped) => parts.filter((part) => part.kind !== dropped).map((part) => part.text).join('');

test('marks only the words that changed', () => {
  assert.deepEqual(wordDiff('write about a 100 word conclusion', 'write a 50 word max conclusion').filter((part) => part.kind !== 'same').map((part) => [part.kind, part.text.trim()]),
    [['removed', 'about'], ['removed', '100'], ['added', '50'], ['added', 'max']]);
});

test('both texts can be rebuilt from the parts', () => {
  for (const [before, after] of [['a b\n\nc', 'a\nb c d'], ['', 'new text'], ['old', ''], ['same', 'same'], ['x '.repeat(3000), 'y '.repeat(3000)]]) {
    const parts = wordDiff(before, after);
    assert.equal(text(parts, 'added'), before);
    assert.equal(text(parts, 'removed'), after);
  }
});
