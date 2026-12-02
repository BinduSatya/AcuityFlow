import test from 'node:test';
import assert from 'node:assert/strict';
import { initialState } from '../src/data/demo.ts';
import { scopedItems, scopedRisks, sprintTotals } from '../src/domain/selectors.ts';

test('Platform totals come from its six tickets', () => {
  const state = initialState();
  assert.deepEqual(sprintTotals(state), { items: 6, planned: 32, completed: 8, blocked: 2 });
});

test('project scope excludes Platform tickets and risks from Client Portal', () => {
  const state = initialState();
  state.projectId = 'prj-portal';
  assert.equal(scopedItems(state).length, 3);
  assert.equal(scopedRisks(state).length, 0);
  assert.deepEqual(sprintTotals(state), { items: 3, planned: 7, completed: 0, blocked: 0 });
});
