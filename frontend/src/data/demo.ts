import type { DemoState, User } from '../domain/types';

export const DEMO_NOW = '2026-12-02T10:00:00+05:30';
export const users: User[] = [
  { id:'usr-amarnadh', name:'Amarnadh Bellamkonda', role:'Project Manager', title:'Project manager' },
  { id:'usr-maya', name:'Maya Singh', role:'Employee', title:'Backend engineer' },
  { id:'usr-nisha', name:'Nisha Rao', role:'Team Lead', title:'Frontend engineer' },
  { id:'usr-kavya', name:'Kavya Menon', role:'HR Admin', title:'HR administrator' },
  { id:'usr-ravi', name:'Ravi Teja', role:'System Admin', title:'System administrator' },
  { id:'usr-aarav', name:'Aarav Shah', role:'Employee', title:'Platform engineer' },
];
const jira = (key:string) => `https://northstar.atlassian.net/browse/${key}`;
const ado = (key:string) => `https://dev.azure.com/northstar/PORTAL/_workitems/edit/${key.split('-')[1]}`;
export const initialState = (): DemoState => ({
 now:DEMO_NOW, activeUserId:'usr-amarnadh', projectId:'prj-acuity', githubHealth:'Healthy', reportRuns:[], audit:[], events:[], assistant:[],
 projects:[
  {id:'prj-acuity',name:'AcuityFlow Platform',source:'Jira · AF',repo:'northstar/acuityflow',sprintId:'spr-24',sprint:'Sprint 24',goal:'Pilot-ready sprint intelligence and evidence-linked reports',dates:'25 Nov–6 Dec 2026',milestoneId:'mil-pilot',milestone:'Pilot release',due:'10 Dec 2026',managerId:'usr-amarnadh',members:['usr-amarnadh','usr-maya','usr-nisha','usr-aarav'],capacity:{'usr-amarnadh':24,'usr-maya':32,'usr-nisha':32,'usr-aarav':32}},
  {id:'prj-portal',name:'Client Portal',source:'Azure DevOps · PORTAL',sprintId:'spr-portal-8',sprint:'Portal Sprint 8',goal:'Prepare client beta for design partner review',dates:'7–18 Dec 2026',milestoneId:'mil-portal-beta',milestone:'Client beta',due:'22 Dec 2026',managerId:'usr-amarnadh',members:['usr-amarnadh','usr-nisha'],capacity:{'usr-amarnadh':16,'usr-nisha':24}},
 ],
 workItems:[
  {key:'AF-101',projectId:'prj-acuity',title:'Permission-filtered ticket search',ownerId:'usr-aarav',status:'Done',points:8,updated:'2026-12-01T16:20:00+05:30',sourceUrl:jira('AF-101'),history:['PR #36 merged; checks passed','Jira status changed to Done'],pr:'#36 · Merged',checks:'Passed'},
  {key:'AF-104',projectId:'prj-acuity',title:'Billing export contract',ownerId:'usr-amarnadh',status:'Blocked',points:3,updated:'2026-11-29T14:00:00+05:30',sourceUrl:jira('AF-104'),history:['29 Nov · Waiting on finance API decision']},
  {key:'AF-117',projectId:'prj-acuity',title:'Responsive sprint board',ownerId:'usr-nisha',status:'In progress',points:5,updated:'2026-12-01T15:30:00+05:30',sourceUrl:jira('AF-117'),history:['PR #42 open; review requested'],pr:'#42 · Open',checks:'Pending review'},
  {key:'AF-125',projectId:'prj-acuity',title:'Daily summary composer',ownerId:'usr-nisha',status:'In review',points:5,updated:'2026-12-01T17:10:00+05:30',sourceUrl:jira('AF-125'),history:['PR #44 open; checks passed'],pr:'#44 · Open',checks:'Passed'},
  {key:'AF-128',projectId:'prj-acuity',title:'SSO callback retry handling',ownerId:'usr-maya',status:'Blocked',points:8,updated:'2026-12-01T09:00:00+05:30',sourceUrl:jira('AF-128'),history:['1 Dec 09:00 · Jira status Blocked','2 Dec 09:40 · PR #41 latest CI run failed'],pr:'#41 · Open',checks:'Failed · 2 Dec 09:40 IST'},
  {key:'AF-132',projectId:'prj-acuity',title:'Risk evidence drawer',ownerId:'usr-maya',status:'Planned',points:3,updated:'2026-11-30T12:00:00+05:30',sourceUrl:jira('AF-132'),history:['Added to Sprint 24']},
  {key:'PORTAL-8',projectId:'prj-portal',title:'Client invitation screen',ownerId:'usr-nisha',status:'Planned',points:3,updated:'2026-12-01T13:00:00+05:30',sourceUrl:ado('PORTAL-8'),history:['Added to Portal Sprint 8']},
  {key:'PORTAL-9',projectId:'prj-portal',title:'Account preferences API',ownerId:'usr-amarnadh',status:'Planned',points:2,updated:'2026-12-01T13:10:00+05:30',sourceUrl:ado('PORTAL-9'),history:['Added to Portal Sprint 8']},
  {key:'PORTAL-10',projectId:'prj-portal',title:'Beta onboarding copy',ownerId:'usr-nisha',status:'Planned',points:2,updated:'2026-12-01T13:20:00+05:30',sourceUrl:ado('PORTAL-10'),history:['Added to Portal Sprint 8']},
 ],
 risks:[
  {id:'risk-billing',projectId:'prj-acuity',title:'Finance API decision is blocking billing export',severity:'Medium',ownerId:'usr-amarnadh',itemKey:'AF-104',evidence:['AF-104 · Jira blocked update, 29 Nov'],detected:'2026-11-29T14:00:00+05:30',state:'Open'},
  {id:'risk-sso',projectId:'prj-acuity',title:'SSO callback retry work is blocked',severity:'Medium',ownerId:'usr-maya',itemKey:'AF-128',evidence:['AF-128 · Jira blocked status, 1 Dec 09:00'],detected:'2026-12-01T09:00:00+05:30',state:'Open'},
 ],
 activities:[{id:'act-41',projectId:'prj-acuity',title:'PR #41 check failed',detail:'AF-128 · CI run, 2 Dec 09:40 IST',at:'2026-12-02T09:40:00+05:30',itemKey:'AF-128',url:'https://github.com/northstar/acuityflow/pull/41'},{id:'act-36',projectId:'prj-acuity',title:'PR #36 merged',detail:'AF-101 · checks passed',at:'2026-12-01T16:20:00+05:30',itemKey:'AF-101',url:'https://github.com/northstar/acuityflow/pull/36'}],
 deliveries:[
  {id:'sample-queued',policy:'pol-review',recipient:'Nisha Rao',channel:'Slack direct message',status:'Queued',detail:'Review reminder scheduled',at:DEMO_NOW},
  {id:'sample-failed',policy:'pol-critical',recipient:'Amarnadh Bellamkonda',channel:'Teams direct message',status:'Failed',detail:'Example failed attempt',at:DEMO_NOW},
  {id:'sample-retried',policy:'pol-critical',recipient:'Amarnadh Bellamkonda',channel:'Teams direct message',status:'Retried',detail:'Example retry',at:DEMO_NOW},
 ],
 notifications:[],
 templates:[{id:'tpl-eng-monthly-v1',name:'Monthly Engineering Review',version:1,published:true,metrics:[
  {name:'Delivery commitments',type:'Quantitative context',weight:25,evidence:'Approved sprint facts'},
  {name:'Quality and follow-through',type:'Qualitative',weight:25,evidence:'Approved PR and review evidence'},
  {name:'Collaboration',type:'Qualitative',weight:25,evidence:'Reviewer examples'},
  {name:'Ownership and problem solving',type:'Qualitative',weight:25,evidence:'Approved blocker and resolution evidence'},
 ]}],
 reviews:[
  {id:'cycle-nov-2026',employeeId:'usr-maya',reviewerId:'usr-nisha',templateId:'tpl-eng-monthly-v1',state:'Self-review open',selfText:'',reviewerText:'',rating:''},
  {id:'cycle-oct-2026',employeeId:'usr-maya',reviewerId:'usr-nisha',templateId:'tpl-eng-monthly-v1',state:'Finalized',selfText:'I improved reliability and supported the team.',reviewerText:'Maya followed through on agreed quality work and helped unblock a release.',rating:'Meets expectations',finalized:'2026-11-15T15:00:00+05:30'},
 ],
});
export const githubEvents = [
 {id:'gh-del-001',title:'PR #41 check run fails',itemKey:'AF-128'},
 {id:'gh-del-002',title:'Reviewer approves PR #42',itemKey:'AF-117'},
 {id:'gh-del-003',title:'PR #44 merges',itemKey:'AF-125'},
 {id:'gh-del-004',title:'Pilot deployment fails',itemKey:''},
 {id:'gh-del-005',title:'GitHub webhook processing fails',itemKey:''},
];
export const person = (id:string) => users.find(u=>u.id===id)?.name ?? id;
export const fmt = (date:string) => new Intl.DateTimeFormat('en-IN',{timeZone:'Asia/Kolkata',day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',hour12:true}).format(new Date(date))+' IST';
