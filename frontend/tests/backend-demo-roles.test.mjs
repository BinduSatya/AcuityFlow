import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const tables = JSON.parse(readFileSync(new URL('../../backend/data/seed/acuityflow_demo_8_users.json', import.meta.url), 'utf8')).tables;

test('backend JSON supplies eight active accounts and both project teams', () => {
  const active = tables.memberships.filter(row => row.status === 'ACTIVE');
  assert.equal(active.length, 8);
  assert.deepEqual(
    active.reduce((counts, row) => ({ ...counts, [row.role]: (counts[row.role] || 0) + 1 }), {}),
    { ADMIN: 1, MANAGER: 2, CONTRIBUTOR: 5 },
  );
  const managers = active.filter(row => row.role === 'MANAGER').map(row => row.employee_id);
  const contributors = active.filter(row => row.role === 'CONTRIBUTOR').map(row => row.employee_id);
  const projects = tables.projects.map(row => row.id);
  assert.equal(projects.length, 2);
  for (const projectId of projects) {
    const projectManagers = tables.project_memberships.filter(row => row.project_id === projectId && row.project_role === 'MANAGER' && row.valid_to === null);
    assert.equal(projectManagers.length, 1);
    assert.ok(managers.includes(projectManagers[0].employee_id));
    for (const contributorId of contributors) {
      assert.ok(tables.project_memberships.some(row => row.project_id === projectId && row.employee_id === contributorId && row.valid_to === null));
      assert.ok(tables.project_tickets.some(join => join.project_id === projectId && tables.ticket_assignments.some(assignment => assignment.project_ticket_id === join.id && assignment.employee_id === contributorId && assignment.ended_at === null)));
    }
  }
  for (const contributorId of contributors) {
    assert.deepEqual(
      tables.manager_assignments.filter(row => row.employee_id === contributorId && row.valid_to === null).map(row => row.manager_employee_id).sort(),
      managers.slice().sort(),
    );
    const reviews = tables.review_assignments.filter(row => row.cycle_id === 'cycle-dec-demo' && row.employee_id === contributorId);
    assert.deepEqual(reviews.map(row => row.reviewer_id).sort(), managers.slice().sort());
    assert.equal(reviews.reduce((total, row) => total + row.reviewer_weight, 0), 100);
  }
});
