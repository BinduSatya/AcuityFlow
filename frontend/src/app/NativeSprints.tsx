import { Alert, Button, MenuItem, Stack, Tab, Tabs, TextField, Typography } from '@mui/material';
import AddRoundedIcon from '@mui/icons-material/AddRounded';
import AssignmentTurnedInOutlinedIcon from '@mui/icons-material/AssignmentTurnedInOutlined';
import AutoAwesomeOutlinedIcon from '@mui/icons-material/AutoAwesomeOutlined';
import CategoryOutlinedIcon from '@mui/icons-material/CategoryOutlined';
import EventRepeatOutlinedIcon from '@mui/icons-material/EventRepeatOutlined';
import FileDownloadOutlinedIcon from '@mui/icons-material/FileDownloadOutlined';
import InsightsOutlinedIcon from '@mui/icons-material/InsightsOutlined';
import PlayArrowRoundedIcon from '@mui/icons-material/PlayArrowRounded';
import RateReviewOutlinedIcon from '@mui/icons-material/RateReviewOutlined';
import StopRoundedIcon from '@mui/icons-material/StopRounded';
import TableChartOutlinedIcon from '@mui/icons-material/TableChartOutlined';
import TrackChangesOutlinedIcon from '@mui/icons-material/TrackChangesOutlined';
import ViewListOutlinedIcon from '@mui/icons-material/ViewListOutlined';
import { useEffect, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { ApiError, write } from '../api/client';
import { type Actor, type Membership, type Project, type Sprint, type WorkItem, businessDate, can, display, EmptyState, Feedback, Panel, sprintElapsed, Status, statusTone, tone, useChange, useList, useRecord } from './native';
import { ActiveSprintProgress } from './SprintProgress';
import { activityLabels, type BurndownDay, SprintWorksheet, type WorkSheet } from './SprintWorksheet';

type Cell = string | number | boolean | null;
type Metric = Record<string, Cell>;
type Scope = {
  id: string; item_id: string; title: string; status: string; included: boolean; version: number;
  category?: string; initial_minutes: number; current_estimate_minutes: number; remaining_minutes: number;
  actual_minutes?: number; actual_by_user?: Record<string, number>; assignee_ids: string[];
  github_issue_number?: number; github_repository?: string; github_labels?: string[];
  github_assignees?: string[]; github_effort?: { label: string | null; login: string | null; burned_minutes: number; estimated_minutes: number }[];
  added_at: string; removed_at: string | null; entry_kind: string;
};
type CapacityRules = { goal?: string | null; working_days?: number; holidays?: number; activity_days?: Record<string, number> };
type Sheet = { summary: Metric; sheet: WorkSheet; capacity_rules?: CapacityRules; tickets: Scope[]; capacity: Metric[]; days: Metric[]; categories: Metric[]; reviewers: Metric[]; working_days: number };
type Snapshot = { id: string; revision: number; business_date: string; completed_count: number; remaining_minutes: number; logged_minutes: number; capacity_minutes: number; metrics: { correction_reason?: string; corrected_by?: string } };
type Entry = { id: string; kind: string; text?: string; title?: string; author_id?: string; author_name?: string; item_id?: string; edited_at?: string };
type Action = { id: string; title: string; status: string; owners: string[]; due_date: string | null; closed_at: string | null; last_completed_at: string | null; retro_entry_key: string; sprint_id: string };
type Retro = { version: number; fields?: Record<string,string>; entries: Entry[]; work_items: Action[] };

const hours = (value: Cell | undefined) => typeof value === 'number' ? (value / 60).toFixed(1) : '—';
const text = (value: Cell | undefined) => value == null ? '—' : typeof value === 'boolean' ? (value ? 'Yes' : 'No') : String(value);
const effortFields = ['baseline_minutes','estimate_minutes','remaining_minutes','logged_minutes','capacity_minutes','added_minutes','removed_minutes','estimate_variance_minutes'];
const outcomes = ['item_count','baseline_count','completed_count','completion_percent','blocked_count','added_count','removed_count','carried_in','carried_out','unresolved_count','cancelled_count'];

function Grid({ columns, rows }: { columns: string[]; rows: React.ReactNode[][] }) {
  return <div className="table-scroll"><table className="workspace-table sprint-sheet">
    <thead><tr>{columns.map(column => <th key={column} scope="col">{column}</th>)}</tr></thead>
    <tbody>{rows.map((row, index) => <tr key={index}>{row.map((cell, col) => <td key={col}>{cell}</td>)}</tr>)}</tbody>
  </table></div>;
}

function MetricGrid({ rows, columns }: { rows: Metric[]; columns: string[] }) {
  return <Grid columns={columns.map(key => display(key.replace('_minutes','_hours')))}
    rows={rows.map(row => columns.map(key => key.endsWith('_minutes') ? hours(row[key]) : text(row[key])))} />;
}

function exportCategories(rows: Metric[]) {
  const columns = ['category','initial_minutes','estimate_minutes','actual_minutes','remaining_minutes'];
  const escape = (value: Cell | undefined) => {
    const raw = text(value);
    const safe = typeof value === 'string' && /^\s*[=+@-]|^[\t\r\n]/.test(raw) ? "'" + raw : raw;
    return '"' + safe.replaceAll('"','""') + '"';
  };
  const content = [columns.join(','),...rows.map(row => columns.map(key => escape(row[key])).join(','))].join('\r\n');
  const url = URL.createObjectURL(new Blob([content],{type:'text/csv;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'sprint-category-effort.csv';
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url),1000);
}

function BurndownSheet({ sheet, sprint }: { sheet: Sheet; sprint: Sprint }) {
  const over = sheet.sheet.estimated_minutes > sheet.sheet.available_minutes;
  const kpis: [string, React.ReactNode, string?, boolean?][] = [
    ['Completed', <>{text(sheet.summary.completed_count)}<small>/ {text(sheet.summary.item_count)}</small></>],
    ['Blockers', text(sheet.summary.blocked_count), undefined, Number(sheet.summary.blocked_count) > 0],
    ['Estimated', hours(sheet.sheet.estimated_minutes), 'h', over],
    ['Burned', hours(sheet.sheet.burned_minutes), 'h'],
    ['Available', hours(sheet.sheet.available_minutes), 'h'],
    ['Working days', sheet.working_days],
  ];
  return <Stack spacing={2.5}>
    <Panel title="Sprint outcomes" subtitle="Headline numbers for this sprint" icon={TrackChangesOutlinedIcon}>
      <div className="kpis">{kpis.map(([label, value, unit, warn]) => <div className={`kpi${warn ? ' warn' : ''}`} key={label}><div className="k">{label}</div><div className="v num">{value}{unit && <small>{unit}</small>}</div></div>)}</div>
      {over && <Alert severity="warning">Estimated effort exceeds available hours by {hours(sheet.sheet.estimated_minutes - sheet.sheet.available_minutes)} hours.</Alert>}
      {sheet.summary.correction_reason && <Alert severity="info">Snapshot revision {text(sheet.summary.snapshot_revision)} · {text(sheet.summary.correction_reason)}</Alert>}
      <details><summary>All outcome metrics</summary><MetricGrid rows={[sheet.summary]} columns={outcomes} /></details>
    </Panel>
    <SprintWorksheet sprintId={sprint.id} version={sprint.version} sheet={sheet.sheet} days={sheet.days as unknown as BurndownDay[]} />
    <Panel title="Daily burndown table" subtitle="Day-by-day numbers behind the chart" icon={TableChartOutlinedIcon} collapsible defaultOpen={false}>
      <MetricGrid rows={sheet.days} columns={['business_date','working_day','ideal_minutes','burned_minutes','actual_remaining_minutes','remaining_minutes','added_count','removed_count']} />
    </Panel>
    {!!sheet.categories.length && <Panel title="Effort by work item category" icon={CategoryOutlinedIcon} collapsible defaultOpen={false}
      action={<Button size="small" startIcon={<FileDownloadOutlinedIcon />} onClick={() => exportCategories(sheet.categories)}>CSV</Button>}>
      <MetricGrid rows={sheet.categories} columns={['category','initial_minutes','estimate_minutes','actual_minutes','remaining_minutes']} /></Panel>}
    {!!sheet.reviewers.length && <Panel title="Review contributions" icon={RateReviewOutlinedIcon} collapsible defaultOpen={false}><MetricGrid rows={sheet.reviewers} columns={['reviewer_id','feedback_assignments','submitted_feedback','pr_reviews']} /></Panel>}
  </Stack>;
}

function ScopeControls({ path, item, sprint, options }: { path: string; item: Scope; sprint: Sprint; options: Sprint[] }) {
  const [estimate, setEstimate] = useState(String(item.current_estimate_minutes));
  const [destination, setDestination] = useState('');
  const change = useChange();
  const closed = sprint.state === 'closed';
  const modify = (operation: string, fields: object = {}) => change.mutate(() => write(`${path}/items/${item.id}/${operation}`, 'POST', { version: item.version, ...fields }));
  return <Stack gap={1}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {!closed && <Stack component="form" direction="row" gap={1} onSubmit={event => { event.preventDefault(); modify('estimate',{ estimate_minutes: Number(estimate) }); }}>
      <TextField label="Revised minutes" type="number" size="small" required value={estimate} onChange={event => setEstimate(event.target.value)} slotProps={{ htmlInput: { min: 0, max: 600000 } }} />
      <Button type="submit" disabled={change.isPending}>Update estimate</Button>
      <Button color="warning" disabled={change.isPending} onClick={() => modify('remove')}>Remove</Button>
    </Stack>}
    {!!options.length && <Stack direction="row" gap={1}>
      <TextField select size="small" label="Destination sprint" value={destination} onChange={event => setDestination(event.target.value)} sx={{ minWidth: 185 }}>
        <MenuItem value="">Choose a sprint</MenuItem>{options.map(v => <MenuItem key={v.id} value={v.id}>{v.name}</MenuItem>)}
      </TextField>
      <Button disabled={!destination || change.isPending} onClick={() => modify(closed ? 'carry' : 'move', { destination_id: destination })}>{closed ? 'Carry forward' : 'Move'}</Button>
    </Stack>}
  </Stack>;
}

function Configuration({ sprint, project, onCreated }: { sprint?: Sprint; project: Project; onCreated?: (id: string) => void }) {
  const [name,setName] = useState(sprint?.name || '');
  const [start,setStart] = useState(sprint?.start_date || businessDate(project.timezone));
  const [end,setEnd] = useState(sprint?.end_date || start);
  const [goal,setGoal] = useState(sprint?.capacity_rules?.goal || '');
  const rules = sprint?.capacity_rules as CapacityRules | undefined;
  const [working,setWorking] = useState(rules?.working_days?.toString() ?? '');
  const [holidays,setHolidays] = useState(rules?.holidays?.toString() ?? '');
  const [activities,setActivities] = useState<Record<string,number>>(rules?.activity_days || {});
  const devDays = working === '' ? null : Number(working) - Number(holidays || 0) - Object.values(activities).reduce((a,b) => a + b, 0);

  const change = useChange();
  return <Stack component="form" spacing={2} onSubmit={event => {
    event.preventDefault();
    change.mutate(async () => {
      const fields = { name: name.trim(), start_date: start, end_date: end, goal: goal.trim() || null,
        working_days: working === '' ? null : Number(working), holidays: holidays === '' ? null : Number(holidays), activity_days: activities };
      if (sprint) await write(`/sprints/${sprint.id}/configuration`,'PUT',{ ...fields, version: sprint.version });
      else { const created = await write<Sprint>(`/projects/${project.id}/sprints`,'POST',fields); onCreated?.(created.id); setName(''); setGoal(''); }
    });
  }}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack direction={{ xs:'column', sm:'row' }} spacing={2}>
      <TextField label="Sprint name" required value={name} onChange={event => setName(event.target.value)} />
      <TextField label="Start date" type="date" required value={start} onChange={event => setStart(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
      <TextField label="End date" type="date" required value={end} onChange={event => setEnd(event.target.value)} slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: start } }} />
    </Stack>
    <TextField label="Sprint goal" value={goal} onChange={event => setGoal(event.target.value)} />
    <Stack direction="row" gap={1} flexWrap="wrap">
      <TextField label="Working days" type="number" value={working} placeholder="From calendar" onChange={event => setWorking(event.target.value)} slotProps={{htmlInput:{min:0,max:367,step:0.5}, inputLabel:{shrink:true}}} />
      <TextField label="Holidays" type="number" value={holidays} placeholder="From calendar" onChange={event => setHolidays(event.target.value)} slotProps={{htmlInput:{min:0,max:367,step:0.5}, inputLabel:{shrink:true}}} />
      {Object.entries(activityLabels).map(([key,label]) => <TextField key={key} label={`${label} (days)`} type="number"
        value={activities[key] ?? 0} onChange={event => setActivities({...activities,[key]:Number(event.target.value) || 0})}
        slotProps={{htmlInput:{min:0,step:0.5}}} />)}
    </Stack>
    <Typography variant="body2">Sprint dev days: {devDays == null ? 'working days and holidays come from the project calendar' : devDays}. Bandwidth and leave are set per member in the burndown sheet.</Typography>
    <Button type="submit" disabled={change.isPending || !name.trim() || end < start || (devDays != null && devDays < 0)} variant="contained" sx={{ alignSelf:'flex-start' }}>{sprint ? 'Save configuration' : 'Create sprint'}</Button>
  </Stack>;
}

const correctionFields = ['completed_count','remaining_minutes','logged_minutes','capacity_minutes'] as const;
function Correct({ path, snapshot }: { path: string; snapshot: Snapshot }) {
  const [values,setValues] = useState(() => Object.fromEntries(correctionFields.map(key => [key, String(snapshot[key])])));
  const [reason,setReason] = useState('');
  const change = useChange();
  return <Stack component="form" gap={1} onSubmit={event => {
    event.preventDefault();
    change.mutate(() => write(`${path}/snapshot-corrections`,'POST',{ ...Object.fromEntries(correctionFields.map(key => [key,Number(values[key])])), reason, snapshot_id:snapshot.id }));
  }}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack direction="row" gap={1} flexWrap="wrap">{correctionFields.map(key => <TextField key={key} size="small" type="number" required label={display(key)} value={values[key]} onChange={event => setValues({...values,[key]:event.target.value})} slotProps={{ htmlInput:{min:0} }} />)}</Stack>
    <TextField label="Correction reason" value={reason} required onChange={event => setReason(event.target.value)} />
    <Button type="submit" disabled={!reason.trim() || change.isPending}>Save a new revision</Button>
  </Stack>;
}

const retroColumns: [string,string][] = [
  ['positive','What went well?'],['blocker','Challenges/blockers'],['unclosed','Review unclosed tickets'],
  ['bug','Bugs identified (platform bugs)'],['previous_bug','Review bugs from previous sprint tickets'],['improvement','What could we improve?'],
];
type Suggestion = { id: string; text: string; source: string };
function RetroEntryCard({ entry, retro, path, manages, actor, members }: { entry: Entry; retro: Retro; path: string; manages: boolean; actor: Actor; members: Membership[] }) {
  const [editing,setEditing] = useState(false);
  const [converting,setConverting] = useState(false);
  const [value,setValue] = useState(entry.text || '');
  const [title,setTitle] = useState(entry.text?.slice(0,160) || '');
  const [owner,setOwner] = useState('');
  const [due,setDue] = useState('');
  const change = useChange();
  const linked = retro.work_items.find(action => action.retro_entry_key === entry.id);
  useEffect(() => {
    if (window.location.hash.endsWith(`#${entry.id}`)) document.getElementById(entry.id)?.scrollIntoView({block:'center'});
  }, [entry.id]);
  return <Stack id={entry.id} spacing={1} className="retro-card">
    <Typography variant="body2" sx={{ whiteSpace:'pre-wrap' }}>{entry.text || entry.title}</Typography>
    {entry.author_id && <Typography variant="caption">{entry.author_name || members.find(person => person.user_id === entry.author_id)?.display_name || entry.author_id}{entry.edited_at && ' · Edited'}</Typography>}
    {entry.item_id && <Link to={`/work-items/${entry.item_id}`}>Related work item</Link>}
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {actor.userId === entry.author_id && can(actor,'work.write') && <Button size="small" onClick={() => setEditing(!editing)}>Edit</Button>}
    {editing && <Stack spacing={1}>
      <TextField multiline label="Edit observation" value={value} onChange={event => setValue(event.target.value)} />
      <Button disabled={!value.trim() || change.isPending} onClick={() => change.mutate(async () => {
        await write(`${path}/entries/${entry.id}`,'PATCH',{ version:retro.version,text:value }); setEditing(false);
      })}>Save edit</Button>
    </Stack>}
    {linked ? <Link to={`/work-items/${linked.id}`}>Open action</Link> : manages && entry.kind !== 'comment' && <Button size="small" onClick={() => setConverting(!converting)}>Create action</Button>}
    {converting && !linked && <Stack spacing={1}>
      <TextField label="Action title" value={title} onChange={event => setTitle(event.target.value)} />
      <TextField label="Owner" select value={owner} onChange={event => setOwner(event.target.value)}><MenuItem value="">Unassigned</MenuItem>{members.map(value => <MenuItem key={value.id} value={value.user_id}>{value.display_name}</MenuItem>)}</TextField>
      <TextField label="Due date" type="date" value={due} onChange={event => setDue(event.target.value)} slotProps={{ inputLabel:{shrink:true} }} />
      <Button disabled={!title.trim() || change.isPending} onClick={() => change.mutate(async () => {
        await write(`${path}/entries/${entry.id}/action`,'POST',{title,due_date:due || null,owner_id:owner || null}); setConverting(false);
      })}>Track action</Button>
    </Stack>}
  </Stack>;
}

function ActionHistory({ actions, project }: { actions: Action[]; project: Project }) {
  const today = businessDate(project.timezone);
  if (!actions.length) return <EmptyState icon={AssignmentTurnedInOutlinedIcon} title="No action items yet">Actions created from retrospective entries show up here.</EmptyState>;
  return <Grid columns={['Action','Owner','Status','Due date','Completed']} rows={actions.map(action => [
    <Link to={`/work-items/${action.id}`}>{action.title}</Link>,action.owners.join(', ') || 'Unassigned',<Status value={action.status} />,
    action.due_date ? `${action.due_date}${action.due_date < today && !['done','cancelled'].includes(action.status) ? ' · Overdue' : ''}` : '—',
    (action.last_completed_at || (action.status === 'done' ? action.closed_at : null))?.slice(0,10) || '—',
  ])} />;
}

function RetroSummary({ sheet, retro }: { sheet: Sheet; retro: Retro }) {
  const total = sheet.sheet.categories.find(c => c.category === 'Total');
  if (!total) return null;
  const count = (kind: string) => retro.entries.filter(e => e.kind === kind).length;
  return <Grid columns={['Total','Closed','Spilled over','Dropped/Hold','Hours burned','Estimated hrs','% of tickets closed','Tickets with bugs from last sprint','Spill-over reasons not listed']}
    rows={[[total.total,total.closed,total.spilled_over,total.dropped_hold,hours(total.burned_minutes),hours(total.estimated_minutes),
      total.closed_percent == null ? '—' : `${total.closed_percent}%`,count('previous_bug'),Math.max(0,total.spilled_over - count('unclosed'))]]} />;
}

function FieldManager({ path, retro, columns }: { path: string; retro: Retro; columns: [string,string][] }) {
  const [fields,setFields] = useState(columns);
  const [label,setLabel] = useState('');
  const change = useChange();
  const used = (key: string) => retro.entries.some(e => e.kind === key);
  const move = (index: number, by: number) => { const next = [...fields]; [next[index],next[index+by]] = [next[index+by],next[index]]; setFields(next); };
  const add = () => {
    const base = label.trim().toLowerCase().replace(/[^a-z0-9]+/g,'_').replace(/^_+|_+$/g,'').replace(/^(?=[0-9])/,'f_').slice(0,32) || 'field';
    let key = base, n = 2;
    while (fields.some(([k]) => k === key)) key = `${base}_${n++}`;
    setFields([...fields,[key,label.trim()]]); setLabel('');
  };
  return <Stack gap={1}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {fields.map(([key,name],index) => <Stack key={key} direction="row" gap={1} alignItems="center">
      <TextField size="small" label={`Field ${index+1}`} value={name} onChange={event => setFields(fields.map(([k,v]) => k === key ? [k,event.target.value] : [k,v]))} sx={{ minWidth:300 }} />
      <Button size="small" disabled={!index} onClick={() => move(index,-1)} aria-label={`Move ${name} up`}>Up</Button>
      <Button size="small" disabled={index === fields.length-1} onClick={() => move(index,1)} aria-label={`Move ${name} down`}>Down</Button>
      <Button size="small" color="warning" disabled={fields.length === 1} onClick={() => {
        if (!used(key) || window.confirm(`"${name}" has entries. Deleting the field hides them. Continue?`)) setFields(fields.filter(([k]) => k !== key));
      }}>Delete</Button>
    </Stack>)}
    <Stack direction="row" gap={1}>
      <TextField size="small" label="New field" value={label} onChange={event => setLabel(event.target.value)} sx={{ minWidth:300 }} />
      <Button size="small" disabled={!label.trim() || fields.length >= 16} onClick={add}>Add field</Button>
    </Stack>
    <Button variant="contained" sx={{ alignSelf:'flex-start' }} disabled={change.isPending || fields.some(([,v]) => !v.trim())}
      onClick={() => change.mutate(() => write(`${path}/fields`,'PUT',{ version:retro.version, fields:Object.fromEntries(fields.map(([k,v]) => [k,v.trim()])) }))}>Save fields</Button>
  </Stack>;
}

function FieldSuggestions({ path: pathProp, field, retro, items, onDraft }: { path: string; field: string; retro: Retro; items: Suggestion[]; onDraft: (text: string) => void }) {
  const storage = `retro-ignored:${pathProp}`;
  const [ignored,setIgnored] = useState<string[]>(() => JSON.parse(window.localStorage.getItem(storage) || '[]'));
  const change = useChange();
  const ignore = (id: string) => { const next = [...ignored,id]; setIgnored(next); window.localStorage.setItem(storage,JSON.stringify(next)); };
  const visible = items.filter(v => !ignored.includes(v.id));
  if (!visible.length) return <Typography variant="body2">No suggestions for this field.</Typography>;
  return <Stack gap={1}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {visible.map(v => <Stack key={v.id} direction={{ xs:'column', sm:'row' }} gap={1} alignItems={{ sm:'center' }} sx={{ p:1, border:'1px dashed var(--af-border)', borderRadius:1 }}>
      <Typography variant="body2" sx={{ whiteSpace:'pre-wrap', flex:1 }}>{v.text}</Typography>
      <Button size="small" variant="contained" disabled={change.isPending} onClick={() => change.mutate(() => write(`${pathProp}/entries`,'POST',{ kind:field, text:v.text }))}>Add</Button>
      <Button size="small" onClick={() => onDraft(v.text)}>Edit first</Button>
      <Button size="small" color="inherit" onClick={() => ignore(v.id)}>Ignore</Button>
    </Stack>)}
    <Typography variant="caption">Suggested from this sprint's tickets{retro && ' · '}source: {visible[0].source === 'rules' ? 'sprint data rules (AI suggestions can replace these)' : visible[0].source}</Typography>
  </Stack>;
}

function RetroSheet({ path, project, manages, actor, members, sheet }: { path: string; project: Project; manages: boolean; actor: Actor; members: Membership[]; sheet?: Sheet }) {
  const record = useRecord<Retro>(path);
  const change = useChange();
  const [kind,setKind] = useState('positive');
  const [entry,setEntry] = useState('');
  const [ticket,setTicket] = useState('');
  const missing = record.error instanceof ApiError && record.error.status === 404;
  const retro = record.data;
  const writer = can(actor,'work.write');
  const suggestions = useRecord<Record<string,Suggestion[]>>(`${path}/suggestions`,!!retro && writer);
  const columns: [string,string][] = retro?.fields ? Object.entries(retro.fields) : retroColumns;
  const selected = columns.some(([key]) => key === kind) ? kind : columns[0][0];
  const groups = columns.map(([key]) => retro?.entries.filter(e => e.kind === key || (key === 'improvement' && e.kind === 'observation')) || []);
  return <Panel title="Retrospective" subtitle="What went well, what didn't, and the actions that came out of it" icon={EventRepeatOutlinedIcon}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Feedback error={missing ? null : record.error} loading={record.isPending}>
      {missing && (manages ? <Button onClick={() => change.mutate(() => write(path,'POST',{}))}>Open retrospective</Button> : <Typography>No retrospective has been published.</Typography>)}
      {retro && <>
        {sheet && <RetroSummary sheet={sheet} retro={retro} />}
        <div className="retro-board">{columns.map(([key,label],index) => <div className="retro-col" key={key}>
          <h3>{label}<span className="section-badge">{groups[index].length}</span></h3>
          {!groups[index].length && <Typography variant="body2" color="text.secondary">No entries yet.</Typography>}
          {groups[index].map(entry => <RetroEntryCard key={entry.id} entry={entry} retro={retro} path={path} manages={manages} actor={actor} members={members} />)}
        </div>)}</div>
        {writer && <details open><summary>Add an entry</summary><Stack component="form" gap={1.5} onSubmit={event => {
          event.preventDefault();
          change.mutate(async () => { await write(`${path}/entries`,'POST',{kind:selected,text:entry,item_id:ticket || null}); setEntry(''); setTicket(''); });
        }}>
          <Stack direction={{ xs:'column', sm:'row' }} gap={1}>
            <TextField select label="Field" value={selected} onChange={event => setKind(event.target.value)} sx={{ minWidth:240 }}>{columns.map(([key,label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}</TextField>
            <TextField select label="Related ticket" value={ticket} onChange={event => setTicket(event.target.value)} sx={{ minWidth:200 }}><MenuItem value="">None</MenuItem>{sheet?.tickets.map(v => <MenuItem key={v.id} value={v.item_id}>{v.title}</MenuItem>)}</TextField>
          </Stack>
          <TextField multiline minRows={2} label="Entry" value={entry} onChange={event => setEntry(event.target.value)} />
          <Button type="submit" variant="contained" disabled={!entry.trim() || change.isPending} sx={{ alignSelf:'flex-start' }}>Add entry</Button>
        </Stack></details>}
        {writer && <details><summary><AutoAwesomeOutlinedIcon fontSize="small" color="primary" />AI suggestions by field</summary>
          <Feedback error={suggestions.error} loading={suggestions.isPending}>
            <Stack gap={2} sx={{ mt:1 }}>{columns.map(([key,label]) => <Stack key={key} gap={1}>
              <Typography variant="subtitle2">{label}</Typography>
              <FieldSuggestions path={path} field={key} retro={retro} items={suggestions.data?.[key] || []} onDraft={text => { setKind(key); setEntry(text); }} />
            </Stack>)}</Stack>
          </Feedback>
        </details>}
        {manages && <details><summary>Configure retrospective fields</summary><FieldManager key={retro.version} path={path} retro={retro} columns={columns} /></details>}
        <div className="field-label">Action items</div>
        <ActionHistory actions={retro.work_items} project={project} />
      </>}
    </Feedback>
  </Panel>;
}

type SprintTab = 'progress' | 'scope' | 'retro' | 'snapshots';

function ScopeItem({ path, item, sprint, options, manages }: { path: string; item: Scope; sprint: Sprint; options: Sprint[]; manages: boolean }) {
  return <details className="disclosure">
    <summary>
      <span className="dot" style={tone(statusTone[item.status] || 'slate')} />
      <span style={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>{item.title}</span>
      <span className="pill num">{hours(item.remaining_minutes)} h left</span>
      <Status value={item.status} />
    </summary>
    <div className="disclosure-body" style={{ padding: '4px 16px 16px', display: 'flex', flexDirection: 'column', gap: 12 }}>
      <Stack direction="row" gap={1} flexWrap="wrap">
        <span className="pill">Initial {hours(item.initial_minutes)} h</span><span className="pill">Estimate {hours(item.current_estimate_minutes)} h</span>
        {item.actual_minutes != null && <span className="pill">Actual {hours(item.actual_minutes)} h</span>}
        {item.github_issue_number && item.github_repository && <a className="pill" href={`https://github.com/${item.github_repository}/issues/${item.github_issue_number}`}>#{item.github_issue_number}</a>}
        <Link to={`/work-items/${item.item_id}`}>Open work item</Link>
      </Stack>
      {manages && <ScopeControls key={item.version} path={path} item={item} sprint={sprint} options={options} />}
    </div>
  </details>;
}

function SprintDetails({ sprint, sprints, project, actor, manages }: { sprint: Sprint; sprints: Sprint[]; project: Project; actor: Actor; manages: boolean }) {
  const [item,setItem] = useState('');
  const [minutes,setMinutes] = useState('60');
  const change = useChange();
  const path = `/sprints/${sprint.id}`;
  const closed = sprint.state === 'closed';
  const report = can(actor,'report.read');
  const routeHash = useLocation().hash;
  const worksheet = useRecord<Sheet>(`${path}/worksheet`,report);
  const scope = useList<Scope>(`${path}/items`);
  const snapshots = useList<Snapshot>(`${path}/snapshots`,closed && manages);
  const items = useList<WorkItem>(`/projects/${project.id}/work-items`,manages && !closed);
  const members = useList<Membership>(`/projects/${project.id}/memberships`);
  const eligible = sprints.filter(v => v.id !== sprint.id && v.state !== 'closed' && (!closed || v.start_date > sprint.end_date));
  const tabs: { value: SprintTab; label: string }[] = [
    ...(report ? [{ value: 'progress' as const, label: 'Progress & burndown' }] : []),
    { value: 'scope', label: `Scope${scope.data ? ` (${scope.data.filter(v => v.included).length})` : ''}` },
    ...(closed ? [{ value: 'retro' as const, label: 'Retrospective' }] : []),
    ...(closed && manages ? [{ value: 'snapshots' as const, label: 'Snapshots' }] : []),
  ];
  const [requested,setTab] = useState<SprintTab>(() => routeHash.length > 1 && closed ? 'retro' : report ? 'progress' : 'scope');
  const tab = tabs.some(v => v.value === requested) ? requested : tabs[0].value;
  const elapsed = sprintElapsed(sprint, businessDate(project.timezone));
  const included = scope.data?.filter(v => v.included) || [];
  const doneCount = included.filter(v => v.status === 'done').length;

  return <Stack gap={2.5}>
    <div className="sprint-hero">
      {change.error && <Alert severity="error">{change.error.message}</Alert>}
      <Stack direction={{ xs:'column', md:'row' }} justifyContent="space-between" gap={2}>
        <div>
          <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap"><Status value={sprint.state} /><span className="pill">{sprint.start_date} → {sprint.end_date}</span><span className="pill">{project.timezone}</span></Stack>
          <h2 style={{ marginTop: 12 }}>{sprint.name}</h2>
          {sprint.capacity_rules?.goal && <Typography color="text.secondary" sx={{ mt: .5 }}><strong>Goal:</strong> {sprint.capacity_rules.goal}</Typography>}
        </div>
        {manages && !closed && <Button variant="contained" startIcon={sprint.state === 'planned' ? <PlayArrowRoundedIcon /> : <StopRoundedIcon />} disabled={change.isPending} sx={{ alignSelf: 'flex-start' }}
          onClick={() => { if (sprint.state === 'planned' || window.confirm(`Close ${sprint.name}? Closed sprints can no longer change scope.`)) change.mutate(() => write(path,'PATCH',{ version:sprint.version, state:sprint.state === 'planned' ? 'active' : 'closed' })); }}>
          {sprint.state === 'planned' ? 'Start sprint' : 'Close sprint'}</Button>}
      </Stack>
      <div className="kpis">
        <div className="kpi"><div className="k">Time elapsed</div><div className="v num">{elapsed.percent}<small>%</small></div><div className="timebar" style={{ marginTop: 10, ...tone('indigo') }}><span style={{ width: `${elapsed.percent}%` }} /></div></div>
        <div className="kpi"><div className="k">Days left</div><div className="v num">{closed ? 0 : elapsed.daysLeft}<small>of {elapsed.total}</small></div></div>
        <div className="kpi"><div className="k">Items done</div><div className="v num">{doneCount}<small>/ {included.length}</small></div><div className="timebar" style={{ marginTop: 10, ...tone('emerald') }}><span style={{ width: `${included.length ? doneCount / included.length * 100 : 0}%` }} /></div></div>
        {worksheet.data && <div className="kpi"><div className="k">Burned</div><div className="v num">{hours(worksheet.data.sheet.burned_minutes)}<small>of {hours(worksheet.data.sheet.estimated_minutes)} h</small></div></div>}
      </div>
      {manages && sprint.state === 'planned' && <details className="disclosure"><summary>Edit sprint configuration</summary><div style={{ padding: '4px 16px 16px' }}><Configuration key={sprint.version} sprint={sprint} project={project} /></div></details>}
    </div>

    <div className="sprint-tabs">
      <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" aria-label={`${sprint.name} views`}>
        {tabs.map(v => <Tab key={v.value} value={v.value} label={v.label} />)}
      </Tabs>
    </div>

    {tab === 'progress' && <Feedback error={worksheet.error} loading={worksheet.isPending} variant="sprint" onRetry={() => { void worksheet.refetch(); }}>{worksheet.data && <BurndownSheet sheet={worksheet.data} sprint={sprint} />}</Feedback>}
    {tab === 'scope' && <Panel title="Sprint scope" subtitle="Expand an item to see effort and move or re-estimate it." icon={ViewListOutlinedIcon} badge={included.length}>
      {manages && !closed && <Stack component="form" direction={{ xs:'column',sm:'row' }} gap={1} onSubmit={event => {
        event.preventDefault(); change.mutate(async () => { await write(`${path}/items`,'POST',{ item_id:item,initial_minutes:Number(minutes) }); setItem(''); });
      }}>
        <TextField select size="small" label="Add backlog ticket or action" value={item} onChange={event => setItem(event.target.value)} sx={{ minWidth:260, flex: 1 }}><MenuItem value="">Select work</MenuItem>{items.data?.filter(v => !['done','cancelled'].includes(v.status) && !scope.data?.some(ticket => ticket.item_id === v.id && ticket.included)).map(v => <MenuItem key={v.id} value={v.id}>{v.title}</MenuItem>)}</TextField>
        <TextField size="small" label="Initial minutes" type="number" required value={minutes} onChange={event => setMinutes(event.target.value)} slotProps={{ htmlInput:{min:0,max:600000} }} sx={{ width: 150 }} />
        <Button type="submit" variant="contained" startIcon={<AddRoundedIcon />} disabled={!item || change.isPending}>Add to sprint</Button>
      </Stack>}
      <Feedback error={scope.error} loading={scope.isPending}>
        {!included.length && <EmptyState icon={ViewListOutlinedIcon} title="No work in this sprint yet">{manages && !closed ? 'Add backlog items above.' : 'Items added to the sprint will appear here.'}</EmptyState>}
        <Stack gap={1}>{included.map(v => <ScopeItem key={v.id} path={path} item={v} sprint={sprint} options={eligible}
          manages={manages && (!closed || ['open','in_progress','blocked'].includes(v.status))} />)}</Stack>
      </Feedback>
    </Panel>}
    {tab === 'snapshots' && <Panel title="Snapshot revisions" subtitle="Correct the closing numbers by saving a new revision." icon={InsightsOutlinedIcon}>
      <Feedback error={snapshots.error} loading={snapshots.isPending}>
        {snapshots.data && <Grid columns={['Date','Revision','Completed','Remaining hours','Logged hours','Capacity hours','Correction']}
          rows={snapshots.data.map(v => [v.business_date,v.revision,v.completed_count,hours(v.remaining_minutes),hours(v.logged_minutes),hours(v.capacity_minutes),v.metrics.correction_reason ? `${v.metrics.correction_reason} · ${members.data?.find(person => person.user_id === v.metrics.corrected_by)?.display_name || v.metrics.corrected_by || '—'}` : '—'])} />}
        {snapshots.data?.[0] && <details className="disclosure"><summary>Correct the latest snapshot</summary><div style={{ padding: '4px 16px 16px' }}><Correct key={snapshots.data[0].id} path={path} snapshot={snapshots.data[0]} /></div></details>}
      </Feedback>
    </Panel>}
    {tab === 'retro' && <RetroSheet path={`${path}/retrospective`} project={project} actor={actor} manages={manages} members={members.data || []} sheet={worksheet.data} />}
  </Stack>;
}

function SprintStrip({ sprints, selected, onSelect, today }: { sprints: Sprint[]; selected?: string; onSelect: (id: string) => void; today: string }) {
  const order = { active: 0, planned: 1, closed: 2 };
  const sorted = [...sprints].sort((a, b) => order[a.state] - order[b.state] || (a.state === 'closed' ? b.start_date.localeCompare(a.start_date) : a.start_date.localeCompare(b.start_date)));
  return <div className="sprint-strip" role="listbox" aria-label="Sprints">
    {sorted.map(sprint => {
      const elapsed = sprintElapsed(sprint, today);
      return <button key={sprint.id} type="button" role="option" aria-selected={sprint.id === selected}
        className={`sprint-chip ${sprint.state}${sprint.id === selected ? ' selected' : ''}`} onClick={() => onSelect(sprint.id)}>
        <span className="name" title={sprint.name}>{sprint.name}</span>
        <Stack direction="row" justifyContent="space-between" alignItems="center" gap={1}><span className="dates">{sprint.start_date} → {sprint.end_date}</span><Status value={sprint.state} /></Stack>
        <div className="timebar"><span style={{ width: `${sprint.state === 'closed' ? 100 : sprint.state === 'planned' ? 0 : elapsed.percent}%` }} /></div>
        <span className="dates">{sprint.state === 'active' ? `${elapsed.daysLeft} days left` : sprint.state === 'planned' ? 'Not started' : 'Finished'}</span>
      </button>;
    })}
  </div>;
}

type PageTab = 'sprint' | 'live' | 'history';

export default function SprintSheets({ actor,project,manages }: { actor: Actor; project: Project; manages: boolean }) {
  const base = `/projects/${project.id}`;
  const report = can(actor,'report.read');
  const sprints = useList<Sprint>(`${base}/sprints`);
  const comparisons = useList<Metric>(`${base}/sprint-comparisons`,report);
  const actions = useList<Action>(`${base}/retrospective-actions`);
  const [params,setParams] = useSearchParams();
  const [page,setPage] = useState<PageTab>('sprint');
  const [planning,setPlanning] = useState(false);
  const sprint = sprints.data?.find(v => v.id === params.get('sprint')) || sprints.data?.find(v => v.state === 'active') || sprints.data?.[0];
  const select = (id: string) => { setParams({sprint:id}); setPlanning(false); setPage('sprint'); };
  return <Stack gap={2.5}>
    <Stack direction="row" justifyContent="space-between" alignItems="center" gap={2} flexWrap="wrap">
      <Tabs value={page} onChange={(_, v) => setPage(v)} aria-label="Sprint pages">
        <Tab value="sprint" label="Sprints" />
        {report && <Tab value="live" label="Live progress & Ask" />}
        <Tab value="history" label="History" />
      </Tabs>
      {manages && page === 'sprint' && <Button variant={planning ? 'outlined' : 'contained'} startIcon={planning ? undefined : <AddRoundedIcon />} onClick={() => setPlanning(v => !v)}>{planning ? 'Cancel' : 'Plan a sprint'}</Button>}
    </Stack>

    {page === 'sprint' && <>
      {manages && planning && <Panel title="Plan a sprint" subtitle="Name and dates are required. Capacity details can be filled in later." icon={AddRoundedIcon}><Configuration project={project} onCreated={select} /></Panel>}
      <Feedback error={sprints.error} loading={sprints.isPending} variant="sprint" onRetry={() => { void sprints.refetch(); }}>
        {sprint ? <>
          <div className="sprint-picker">
            <TextField select size="small" label="Selected sprint" value={sprint.id} onChange={event => select(event.target.value)}>
              {[...(sprints.data || [])].sort((a, b) => {
                const order = { active: 0, planned: 1, closed: 2 };
                return order[a.state] - order[b.state] || (a.state === 'closed' ? b.start_date.localeCompare(a.start_date) : a.start_date.localeCompare(b.start_date));
              }).map(option => <MenuItem key={option.id} value={option.id}>{option.name} — {display(option.state)}</MenuItem>)}
            </TextField>
          </div>
          <SprintDetails key={sprint.id} sprint={sprint} sprints={sprints.data || []} project={project} actor={actor} manages={manages} />
        </> : <EmptyState icon={EventRepeatOutlinedIcon} title="No sprints yet">{manages ? 'Use “Plan a sprint” to create the first one.' : 'Sprints planned for this project will appear here.'}</EmptyState>}
      </Feedback>
    </>}
    {page === 'live' && report && <ActiveSprintProgress />}
    {page === 'history' && <>
      {report && <Panel title="Historical sprint comparisons" subtitle="Outcome and effort numbers across past sprints" icon={InsightsOutlinedIcon} collapsible>
        <Feedback error={comparisons.error} loading={comparisons.isPending}>{comparisons.data?.length ? <MetricGrid rows={comparisons.data} columns={['name','end_date',...outcomes,...effortFields]} /> : <EmptyState title="No closed sprints to compare" />}</Feedback></Panel>}
      <Panel title="Retrospective action history" subtitle="Every action raised in a retrospective, with its owner and status" icon={AssignmentTurnedInOutlinedIcon} badge={actions.data?.length} collapsible>
        <Feedback error={actions.error} loading={actions.isPending}><ActionHistory actions={actions.data || []} project={project} /></Feedback></Panel>
    </>}
  </Stack>;
}
