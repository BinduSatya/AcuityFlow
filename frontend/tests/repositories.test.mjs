import assert from 'node:assert/strict';
import { test } from 'node:test';
import { groupRepositories } from '../src/app/repositoryModel.ts';

test('repository directory groups project mappings by canonical provider identity', () => {
  const base = { provider: 'github', state: 'active', poll_enabled: true, last_success_at: null };
  const rows = [
    { ...base, id: 'connection-a', project_id: 'project-a', repository: 'org/service', repository_id: '142' },
    { ...base, id: 'connection-b', project_id: 'project-b', repository: 'org/service', repository_id: '142', last_success_at: '2026-12-05T09:00:00Z' },
    { ...base, id: 'connection-c', project_id: 'project-a', repository: 'other/service', repository_id: '143' },
  ];
  const grouped = groupRepositories(rows);
  assert.equal(grouped.length, 2);
  assert.deepEqual(grouped.find(row => row.key === 'github:142')?.connections.map(row => row.project_id), ['project-a', 'project-b']);
  assert.equal(grouped.find(row => row.key === 'github:142')?.lastSuccessAt, '2026-12-05T09:00:00Z');
  assert.equal(grouped.find(row => row.key === 'github:143')?.connections.length, 1);
});
