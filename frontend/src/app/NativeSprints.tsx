import { Alert, Button, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ApiError, write } from '../api/client';
import { type Actor, type Membership, type Project, type Sprint, type WorkItem, businessDate, can, display, Feedback, Panel, Status, useChange, useList, useRecord } from './native';

type Cell = string | number | boolean | null;
type Metric = Record<string, Cell>;
type Scope = {
  id: string; item_id: string; title: string; status: string; included: boolean; version: number;
  category?: string; initial_minutes: number; current_estimate_minutes: number; remaining_minutes: number;
  actual_minutes?: number; actual_by_user?: Record<string, number>; assignee_ids: string[];
  added_at: string; removed_at: string | null; entry_kind: string;
};
type Sheet = { summary: Metric; tickets: Scope[]; capacity: Metric[]; days: Metric[]; categories: Metric[]; reviewers: Metric[]; working_days: number };
type Snapshot = { id: string; revision: number; business_date: string; completed_count: number; remaining_minutes: number; logged_minutes: number; capacity_minutes: number; metrics: { correction_reason?: string; corrected_by?: string } };
type Entry = { id: string; kind: string; text?: string; title?: string; author_id?: string; author_name?: string; item_id?: string; edited_at?: string };
type Action = { id: string; title: string; status: string; owners: string[]; due_date: string | null; closed_at: string | null; last_completed_at: string | null; retro_entry_key: string; sprint_id: string };
type Retro = { version: number; entries: Entry[]; work_items: Action[] };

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

function Chart({ rows }: { rows: Metric[] }) {
  const fields = ['remaining_minutes', 'ideal_minutes'];
  const maximum = Math.max(1, ...rows.flatMap(row => fields.map(key => Number(row[key]) || 0)));
  const coordinate = (index: number, value: number) => [42 + index * 532 / Math.max(1, rows.length - 1), 148 - value * 124 / maximum];
  return <div className="burndown-chart" role="img" aria-label="Actual and ideal remaining effort by sprint day">
    <svg viewBox="0 0 600 180" aria-hidden="true">
      <line x1="42" y1="148" x2="580" y2="148" className="chart-axis" />
      <line x1="42" y1="20" x2="42" y2="148" className="chart-axis" />
      <text x="0" y="25" fill="currentColor" fontSize="12">{hours(maximum)} h</text>
      <text x="12" y="148" fill="currentColor" fontSize="12">0 h</text>
      {fields.map((field, series) => {
        const points = rows.flatMap((row, index) => typeof row[field] === 'number' ? [coordinate(index, row[field])] : []);
        const stroke = series ? '#bf7c28' : 'var(--af-brand)';
        return <g key={field}><polyline points={points.map(pair => pair.join(',')).join(' ')} fill="none" stroke={stroke} strokeWidth="2" strokeDasharray={series ? '6 4' : undefined} />
          {points.map(([x,y]) => <circle key={x} cx={x} cy={y} r="2.5" fill={stroke} />)}</g>;
      })}
    </svg>
    <div className="chart-labels"><span>{text(rows[0]?.business_date)}</span><span>Actual (solid) · Ideal (dashed)</span><span>{text(rows.at(-1)?.business_date)}</span></div>
  </div>;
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

function BurndownSheet({ sheet, members }: { sheet: Sheet; members: Membership[] }) {
  const owner = (id: string) => members.find(member => member.user_id === id)?.display_name || id;
  return <Stack spacing={2}>
    <Panel title="Sprint outcomes">
      <Typography>{sheet.working_days} working days ? {text(sheet.summary.completed_count)} of {text(sheet.summary.item_count)} in-scope work items completed</Typography>
      <Typography variant="body2">{text(sheet.summary.blocked_count)} unresolved blockers ? {hours(sheet.summary.estimate_minutes)} h estimated ? {hours(sheet.summary.capacity_minutes)} h available</Typography>
      {typeof sheet.summary.estimate_minutes === 'number' && typeof sheet.summary.capacity_minutes === 'number' &&
        sheet.summary.estimate_minutes > sheet.summary.capacity_minutes &&
        <Alert severity="warning">Estimated effort exceeds available capacity by {hours(sheet.summary.estimate_minutes - sheet.summary.capacity_minutes)} hours.</Alert>}
      <Typography variant="body2">Completion percentage uses work items in scope as its denominator.</Typography>
      {sheet.summary.correction_reason && <Alert severity="info">Snapshot revision {text(sheet.summary.snapshot_revision)} ? {text(sheet.summary.correction_reason)}</Alert>}
      <MetricGrid rows={[sheet.summary]} columns={outcomes} />
      <MetricGrid rows={[sheet.summary]} columns={effortFields} />
    </Panel>
    <Panel title="Daily burndown">
      <Chart rows={sheet.days} />
      <MetricGrid rows={sheet.days} columns={['business_date','working_day','ideal_minutes','remaining_minutes','added_count','removed_count','snapshot_date']} />
    </Panel>
    <Panel title="Tickets and team effort">
      <Typography variant="body2">Actual hours include approved worklogs. Member-level effort is displayed according to project access.</Typography>
      <Grid columns={['Category','Ticket','Status','Owner','Initial hours','Estimated hours','Burned hours','Remaining hours', ...sheet.capacity.map(v => text(v.display_name)), 'Scope','Added','Removed']}
        rows={sheet.tickets.map(v => [v.category || '?',<Link to={`/work-items/${v.item_id}`}>{v.title || 'Work item'}</Link>,
          display(v.status || 'unknown'),(v.assignee_ids || []).map(owner).join(', ') || 'Unassigned',hours(v.initial_minutes),
          hours(v.current_estimate_minutes),hours(v.actual_minutes),hours(v.remaining_minutes),
          ...sheet.capacity.map(m => hours(v.actual_by_user?.[String(m.user_id)])),display(v.entry_kind),v.added_at.slice(0,10),v.removed_at?.slice(0,10) || '?'])} />
    </Panel>
    <Panel title="Team capacity">
      <Typography variant="body2">Available hours are scheduled hours less approved leave and allocations, with a floor of zero per day. Utilization is approved logged hours divided by available hours.</Typography>
      <MetricGrid rows={sheet.capacity} columns={['display_name','scheduled_minutes','leave_minutes','allocated_minutes','available_minutes','logged_minutes','utilization_percent']} />
    </Panel>
    <Panel title="Effort by category"><Button onClick={() => exportCategories(sheet.categories)} disabled={!sheet.categories.length}>Download category effort CSV</Button><MetricGrid rows={sheet.categories} columns={['category','initial_minutes','estimate_minutes','actual_minutes','remaining_minutes']} /></Panel>
    {!!sheet.reviewers.length && <Panel title="Review contributions"><MetricGrid rows={sheet.reviewers} columns={['reviewer_id','feedback_assignments','submitted_feedback','pr_reviews']} /></Panel>}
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
  const change = useChange();
  return <Stack component="form" spacing={2} onSubmit={event => {
    event.preventDefault();
    change.mutate(async () => {
      const fields = { name: name.trim(), start_date: start, end_date: end, goal: goal.trim() || null };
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
    <Button type="submit" disabled={change.isPending || !name.trim() || end < start} variant="contained" sx={{ alignSelf:'flex-start' }}>{sprint ? 'Save configuration' : 'Create sprint'}</Button>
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

const retroColumns = [
  ['positive','What went well?'],['blocker','Challenges and blockers'],['unclosed','Review unclosed tickets'],
  ['bug','Platform bugs identified'],['previous_bug','Bugs from previous sprints'],['improvement','What could we improve?'],['comment','Comments'],
];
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
    if (window.location.hash === `#${entry.id}`) document.getElementById(entry.id)?.scrollIntoView({block:'center'});
  }, [entry.id]);
  return <Stack id={entry.id} spacing={1} sx={{ minWidth:170 }}>
    <Typography variant="body2" sx={{ whiteSpace:'pre-wrap' }}>{entry.text || entry.title}</Typography>
    {entry.author_id && <Typography variant="caption">{entry.author_name || members.find(person => person.user_id === entry.author_id)?.display_name || entry.author_id}{entry.edited_at && ' ? Edited'}</Typography>}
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
  return <Grid columns={['Action','Owner','Status','Due date','Completed']} rows={actions.map(action => [
    <Link to={`/work-items/${action.id}`}>{action.title}</Link>,action.owners.join(', ') || 'Unassigned',display(action.status),
    action.due_date ? `${action.due_date}${action.due_date < today && !['done','cancelled'].includes(action.status) ? ' ? Overdue' : ''}` : '?',
    (action.last_completed_at || (action.status === 'done' ? action.closed_at : null))?.slice(0,10) || '?',
  ])} />;
}

function RetroSheet({ path, project, manages, actor, members, sheet }: { path: string; project: Project; manages: boolean; actor: Actor; members: Membership[]; sheet?: Sheet }) {
  const record = useRecord<Retro>(path);
  const change = useChange();
  const [kind,setKind] = useState('positive');
  const [entry,setEntry] = useState('');
  const [ticket,setTicket] = useState('');
  const missing = record.error instanceof ApiError && record.error.status === 404;
  const retro = record.data;
  const groups = retroColumns.map(([key]) => retro?.entries.filter(e => e.kind === key || (key === 'improvement' && e.kind === 'observation')) || []);
  return <Panel title="Retrospective worksheet">
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Feedback error={missing ? null : record.error} loading={record.isPending}>
      {missing && (manages ? <Button onClick={() => change.mutate(() => write(path,'POST',{}))}>Open retrospective</Button> : <Typography>No retrospective has been published.</Typography>)}
      {retro && <>
        {sheet && <MetricGrid rows={[sheet.summary]} columns={['item_count','completed_count','carried_out','logged_minutes','baseline_minutes','completion_percent']} />}
        <Grid columns={retroColumns.map(([,label]) => label)} rows={Array.from({length:Math.max(1,...groups.map(group => group.length))},(_,i) => groups.map(group => group[i]
          ? <RetroEntryCard key={group[i].id} entry={group[i]} retro={retro} path={path} manages={manages} actor={actor} members={members} /> : '?'))} />
        {can(actor,'work.write') && <Stack component="form" gap={1} onSubmit={event => {
          event.preventDefault();
          change.mutate(async () => { await write(`${path}/entries`,'POST',{kind,text:entry,item_id:ticket || null}); setEntry(''); setTicket(''); });
        }}>
          <Stack direction="row" gap={1}>
            <TextField select label="Observation type" value={kind} onChange={event => setKind(event.target.value)} sx={{ minWidth:200 }}>{retroColumns.map(([key,label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}</TextField>
            <TextField select label="Related ticket" value={ticket} onChange={event => setTicket(event.target.value)} sx={{ minWidth:200 }}><MenuItem value="">None</MenuItem>{sheet?.tickets.map(v => <MenuItem key={v.id} value={v.item_id}>{v.title}</MenuItem>)}</TextField>
          </Stack>
          <TextField multiline label="Observation" value={entry} onChange={event => setEntry(event.target.value)} />
          <Button type="submit" disabled={!entry.trim() || change.isPending}>Add observation</Button>
        </Stack>}
        <Typography variant="h6">Action items</Typography>
        <ActionHistory actions={retro.work_items} project={project} />
      </>}
    </Feedback>
  </Panel>;
}

function SprintDetails({ sprint, sprints, project, actor, manages }: { sprint: Sprint; sprints: Sprint[]; project: Project; actor: Actor; manages: boolean }) {
  const [item,setItem] = useState('');
  const [minutes,setMinutes] = useState('60');
  const change = useChange();
  const path = `/sprints/${sprint.id}`;
  const closed = sprint.state === 'closed';
  const report = can(actor,'report.read');
  const worksheet = useRecord<Sheet>(`${path}/worksheet`,report);
  const scope = useList<Scope>(`${path}/items`);
  const snapshots = useList<Snapshot>(`${path}/snapshots`,closed && manages);
  const items = useList<WorkItem>(`/projects/${project.id}/work-items`,manages && !closed);
  const members = useList<Membership>(`/projects/${project.id}/memberships`);
  const eligible = sprints.filter(v => v.id !== sprint.id && v.state !== 'closed' && (!closed || v.start_date > sprint.end_date));
  return <Stack gap={2}>
    <Panel title={sprint.name}>
      {change.error && <Alert severity="error">{change.error.message}</Alert>}
      <Stack direction="row" gap={2}><Status value={sprint.state} /><Typography>{sprint.start_date} to {sprint.end_date} ? {project.timezone}</Typography></Stack>
      {sprint.capacity_rules?.goal && <Typography>{sprint.capacity_rules.goal}</Typography>}
      {manages && sprint.state === 'planned' && <details><summary>Edit sprint configuration</summary><Configuration key={sprint.version} sprint={sprint} project={project} /></details>}
      {manages && !closed && <>
        <Button disabled={change.isPending} onClick={() => change.mutate(() => write(path,'PATCH',{ version:sprint.version, state:sprint.state === 'planned' ? 'active' : 'closed' }))}>{sprint.state === 'planned' ? 'Start sprint' : 'Close sprint'}</Button>
        <Stack component="form" direction={{ xs:'column',sm:'row' }} gap={1} onSubmit={event => {
          event.preventDefault(); change.mutate(async () => { await write(`${path}/items`,'POST',{ item_id:item,initial_minutes:Number(minutes) }); setItem(''); });
        }}>
          <TextField select label="Backlog ticket or action" value={item} onChange={event => setItem(event.target.value)} sx={{ minWidth:200 }}><MenuItem value="">Select work</MenuItem>{items.data?.filter(v => !['done','cancelled'].includes(v.status) && !scope.data?.some(ticket => ticket.item_id === v.id && ticket.included)).map(v => <MenuItem key={v.id} value={v.id}>{v.title}</MenuItem>)}</TextField>
          <TextField label="Initial minutes" type="number" required value={minutes} onChange={event => setMinutes(event.target.value)} slotProps={{ htmlInput:{min:0,max:600000} }} />
          <Button type="submit" disabled={!item || change.isPending}>Add to sprint</Button>
        </Stack>
      </>}
    </Panel>
    {report && <Feedback error={worksheet.error} loading={worksheet.isPending}>{worksheet.data && <BurndownSheet sheet={worksheet.data} members={members.data || []} />}</Feedback>}
    {manages && <Panel title="Manage sprint scope">
      <Feedback error={scope.error} loading={scope.isPending}>
        {scope.data?.filter(v => v.included && (!closed || ['open','in_progress','blocked'].includes(v.status))).map(v => <Stack key={v.id} spacing={1}>
          <Link to={`/work-items/${v.item_id}`}>{v.title}</Link><ScopeControls key={v.version} path={path} item={v} sprint={sprint} options={eligible} />
        </Stack>)}
      </Feedback>
    </Panel>}
    {closed && manages && <Panel title="Snapshot revisions">
      <Feedback error={snapshots.error} loading={snapshots.isPending}>
        {snapshots.data && <Grid columns={['Date','Revision','Completed','Remaining hours','Logged hours','Capacity hours','Correction']}
          rows={snapshots.data.map(v => [v.business_date,v.revision,v.completed_count,hours(v.remaining_minutes),hours(v.logged_minutes),hours(v.capacity_minutes),v.metrics.correction_reason ? `${v.metrics.correction_reason} ? ${members.data?.find(person => person.user_id === v.metrics.corrected_by)?.display_name || v.metrics.corrected_by || '?'}` : '?'])} />}
        {snapshots.data?.[0] && <Correct key={snapshots.data[0].id} path={path} snapshot={snapshots.data[0]} />}
      </Feedback>
    </Panel>}
    {closed && <RetroSheet path={`${path}/retrospective`} project={project} actor={actor} manages={manages} members={members.data || []} sheet={worksheet.data} />}
  </Stack>;
}

export default function SprintSheets({ actor,project,manages }: { actor: Actor; project: Project; manages: boolean }) {
  const base = `/projects/${project.id}`;
  const sprints = useList<Sprint>(`${base}/sprints`);
  const comparisons = useList<Metric>(`${base}/sprint-comparisons`,can(actor,'report.read'));
  const actions = useList<Action>(`${base}/retrospective-actions`);
  const [params,setParams] = useSearchParams();
  const sprint = sprints.data?.find(v => v.id === params.get('sprint')) || sprints.data?.[0];
  const select = (id: string) => setParams({sprint:id});
  return <Stack gap={2}>
    {manages && <Panel title="Plan a sprint"><Configuration project={project} onCreated={select} /></Panel>}
    <Feedback error={sprints.error} loading={sprints.isPending}>
      {sprint ? <>
        <TextField select label="Sprint" value={sprint.id} onChange={event => select(event.target.value)} sx={{maxWidth:350}}>{sprints.data?.map(v => <MenuItem key={v.id} value={v.id}>{v.name}</MenuItem>)}</TextField>
        <SprintDetails key={sprint.id} sprint={sprint} sprints={sprints.data || []} project={project} actor={actor} manages={manages} />
      </> : <Alert severity="info">No sprints have been planned for this project.</Alert>}
    </Feedback>
    {can(actor,'report.read') && <Panel title="Historical sprint comparisons"><Feedback error={comparisons.error} loading={comparisons.isPending}><MetricGrid rows={comparisons.data || []} columns={['name','end_date',...outcomes,...effortFields]} /></Feedback></Panel>}
    <Panel title="Retrospective action history"><Feedback error={actions.error} loading={actions.isPending}><ActionHistory actions={actions.data || []} project={project} /></Feedback></Panel>
  </Stack>;
}
