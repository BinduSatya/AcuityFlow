export const metrics = [
  { label: 'Sprint progress', value: '67%', helper: '42 of 63 points', trend: '+9% this week', tone: 'primary' },
  { label: 'Delivery confidence', value: '82%', helper: 'On track', trend: '+4% vs yesterday', tone: 'success' },
  { label: 'Open risks', value: '7', helper: '2 require action', trend: '-3 since Monday', tone: 'warning' },
  { label: 'Team focus', value: '88%', helper: '14 contributors', trend: 'Healthy workload', tone: 'secondary' },
];

export const risks = [
  { id: 'AF-128', title: 'SSO callback intermittently failing', owner: 'Maya Singh', severity: 'High', age: '2d', evidence: '3 failed test runs · no update in 31h' },
  { id: 'AF-104', title: 'Billing export schema is undecided', owner: 'Aarav Shah', severity: 'High', age: '3d', evidence: 'Blocked by finance API contract' },
  { id: 'AF-117', title: 'Mobile sprint board exceeds estimate', owner: 'Nisha Rao', severity: 'Medium', age: '1d', evidence: '8h logged against 5h estimate' },
];

export const workItems = [
  { key: 'AF-132', title: 'Add confidence evidence drawer', assignee: 'Ishaan', status: 'In progress', points: 5, updated: '24m ago' },
  { key: 'AF-128', title: 'Fix SSO callback retry handling', assignee: 'Maya', status: 'Blocked', points: 8, updated: '31h ago' },
  { key: 'AF-125', title: 'Build daily summary composer', assignee: 'Nisha', status: 'Review', points: 5, updated: '2h ago' },
  { key: 'AF-121', title: 'Permission-filtered ticket search', assignee: 'Aarav', status: 'Done', points: 8, updated: '4h ago' },
  { key: 'AF-117', title: 'Responsive sprint board', assignee: 'Nisha', status: 'In progress', points: 3, updated: '1d ago' },
  { key: 'AF-104', title: 'Define billing export contract', assignee: 'Aarav', status: 'Blocked', points: 3, updated: '3d ago' },
];

export const team = [
  { name: 'Maya Singh', role: 'Backend engineer', initials: 'MS', load: 78, done: 11, risk: '1 blocker' },
  { name: 'Nisha Rao', role: 'Frontend engineer', initials: 'NR', load: 92, done: 8, risk: 'Over capacity' },
  { name: 'Aarav Shah', role: 'Platform engineer', initials: 'AS', load: 70, done: 13, risk: '1 blocker' },
  { name: 'Ishaan Verma', role: 'AI engineer', initials: 'IV', load: 61, done: 9, risk: 'Healthy' },
];

export const navGroups = [
  { title: 'Workspace', items: ['Overview', 'Sprint cockpit', 'Work items', 'People', 'Reports'] },
  { title: 'Intelligence', items: ['Ask Acuity', 'Performance reviews'] },
  { title: 'Configure', items: ['Integrations', 'Administration'] },
];
