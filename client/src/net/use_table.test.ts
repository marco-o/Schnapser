// The chat kept on the table page: merged by id, in order, bounded.
// Run: npm test.

import assert from 'node:assert/strict';
import {test} from 'node:test';

import type {ChatMessage} from './api.ts';
import {addChat} from './use_table.ts';

const line = (id: number): ChatMessage => ({id, seat: 0, name: 'Anna', text: `m${id}`, at: id});

test('a reconnect resends lines already shown: they are not doubled', () => {
  const shown = addChat([], [line(1), line(2)]);
  assert.deepEqual(
    addChat(shown, [line(2), line(3), line(1)]).map(m => m.id),
    [1, 2, 3],
  );
  assert.equal(addChat(shown, [line(1)]), shown);
});

test('only the newest 200 lines are kept', () => {
  const many = Array.from({length: 250}, (_, i) => line(i + 1));
  const kept = addChat([], many);
  assert.equal(kept.length, 200);
  assert.equal(kept[0]?.id, 51);
});
