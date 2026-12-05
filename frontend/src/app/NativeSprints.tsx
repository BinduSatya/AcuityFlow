import { Alert, Button, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { ApiError, write } from '../api/client';
import { type Actor, type Project, type Sprint, type WorkItem, businessDate, can, display, Feedback, Panel, Status, useChange, useList, useRecord } from './native';

type Retro = { state: string; entries: { id: string; kind: string; text?: string; title?: string }[] };
type DashboardRow = Record<string, string | number | boolean | null | string[]>;

const views = [
  { id: 'overview', label: 'Overview', columns: ['item_count', 'completed_count', 'remaining_minutes', 'logged_minutes', 'capacity_minutes'] },
  { id: 'burndown', label: 'Burndown', columns: ['business_date', 'completed_count', 'remaining_minutes', 'logged_minutes', 'capacity_minutes'] },
  { id: 'tickets', label: 'Tickets', columns: ['title', 'status', 'priority', 'severity', 'initial_minutes', 'remaining_minutes'] },
  { id: 'capacity', label: 'Capacity', columns: ['user_id', 'allocated_minutes', 'leave_minutes', 'logged_minutes', 'capacity_minutes'] },
  { id: 'categories', label: 'Categories', columns: ['category', 'item_count', 'completed_count', 'initial_minutes', 'remaining_minutes'] },
  { id: 'reviewers', label: 'Reviewers', columns: ['reviewer_id', 'feedback_assignments', 'submitted_feedback'] },
];

function BurndownChart({ rows }: { rows: DashboardRow[] }) {
  const points = rows.map(row => typeof row.remaining_minutes === 'number' ? row.remaining_minutes : null);
  const valid = points.map((value, index) => ({ value, index })).filter((point): point is { value: number; index: number } => point.value !== null);
  if (!valid.length) return <Alert severity="info">No remaining-effort snapshots are available for this sprint.</Alert>;
  const maximum = Math.max(1, ...valid.map(point => point.value));
  const coordinate = (point: { value: number; index: number }) => `${40 + point.index * 520 / Math.max(1, points.length - 1)},${150 - point.value * 120 / maximum}`;
  const segments: string[] = [];
  let previous = -2;
  valid.forEach(point => { segments.push(`${point.index === previous + 1 ? 'L' : 'M'}${coordinate(point)}`); previous = point.index; });
  return <div className="burndown-chart" role="img" aria-label={`Remaining effort by business date, from ${valid[0].value} to ${valid[valid.length - 1].value} minutes across ${valid.length} recorded dates`}>
    <svg viewBox="0 0 600 180" preserveAspectRatio="none" aria-hidden="true">
      <line x1="40" y1="150" x2="560" y2="150" className="chart-axis" />
      <line x1="40" y1="30" x2="40" y2="150" className="chart-axis" />
      <path d={segments.join(' ')} className="chart-line" />
      {valid.map(point => { const [cx, cy] = coordinate(point).split(','); return <circle key={point.index} cx={cx} cy={cy} r="4" className="chart-point" />; })}
    </svg>
    <div className="chart-labels"><span>{String(rows[valid[0].index].business_date || '')}</span><span>Remaining effort · minutes</span><span>{String(rows[valid[valid.length - 1].index].business_date || '')}</span></div>
  </div>;
}

function SprintDetails({ sprint, project, actor, manages }: { sprint: Sprint; project: Project; actor: Actor; manages: boolean }) {
  const [viewId, setViewId] = useState('overview');
  const [item, setItem] = useState('');
  const [minutes, setMinutes] = useState('60');
  const [observation, setObservation] = useState('');
  const [action, setAction] = useState('');
  const view = views.find(row => row.id === viewId) || views[0];
  const path = `/sprints/${sprint.id}`;
  const canReport = can(actor, 'report.read');
  const dashboard = useList<DashboardRow>(`${path}/dashboard/${view.id}`, canReport);
  const items = useList<WorkItem>(`/projects/${project.id}/work-items`, manages && sprint.state !== 'closed');
  const retrospective = useRecord<Retro>(`${path}/retrospective`, sprint.state === 'closed');
  const change = useChange();
  const missingRetro = retrospective.error instanceof ApiError && retrospective.error.status === 404;

  return <Stack spacing={2}>
    <Panel title={sprint.name}>
      {change.error && <Alert severity="error">{change.error.message}</Alert>}
      <Stack direction="row" spacing={2} alignItems="center"><Status value={sprint.state} /><Typography>{sprint.start_date} to {sprint.end_date}</Typography></Stack>
      {manages && sprint.state !== 'closed' && <>
        <Button variant="outlined" sx={{ alignSelf: 'flex-start' }} disabled={change.isPending} onClick={() => change.mutate(() => write(path, 'PATCH', { version: sprint.version, state: sprint.state === 'planned' ? 'active' : 'closed' }))}>{sprint.state === 'planned' ? 'Start sprint' : 'Close sprint'}</Button>
        <Stack component="form" direction={{ xs: 'column', sm: 'row' }} spacing={2} onSubmit={event => {
          event.preventDefault();
          change.mutate(async () => { await write(`${path}/items`, 'POST', { item_id: item, initial_minutes: Number(minutes) }); setItem(''); });
        }}>
          <TextField select label="Work item" value={item} onChange={event => setItem(event.target.value)} sx={{ minWidth: 190 }}>
            <MenuItem value="">Select a project item</MenuItem>{items.data?.map(row => <MenuItem key={row.id} value={row.id}>{row.title}</MenuItem>)}
          </TextField>
          <TextField label="Estimated minutes" type="number" required value={minutes} onChange={event => setMinutes(event.target.value)} slotProps={{ htmlInput: { min: 0, max: 600000 } }} />
          <Button type="submit" variant="contained" disabled={!item || change.isPending}>Add to sprint</Button>
        </Stack>
      </>}
    </Panel>
    {canReport && <Panel title="Sprint dashboard">
      <TextField select size="small" label="Report" value={view.id} onChange={event => setViewId(event.target.value)} sx={{ maxWidth: 250 }}>
        {views.filter(row => row.id !== 'reviewers' || can(actor, 'review.read')).map(row => <MenuItem key={row.id} value={row.id}>{row.label}</MenuItem>)}
      </TextField>
      <Feedback error={dashboard.error} loading={dashboard.isPending}>
        {view.id === 'burndown' && !!dashboard.data?.length && <BurndownChart rows={dashboard.data} />}
        {!dashboard.data?.length ? <Typography color="text.secondary">No {view.label.toLowerCase()} records.</Typography>
          : <div className="table-scroll"><table className="workspace-table"><thead><tr>{view.columns.map(column => <th key={column} scope="col">{display(column)}</th>)}</tr></thead><tbody>
            {dashboard.data.map((record, index) => <tr key={`${index}:${record.id || record.business_date || ''}`}>{view.columns.map(column => <td key={column}>{record[column] == null ? '—' : String(record[column])}</td>)}</tr>)}
          </tbody></table></div>}
      </Feedback>
    </Panel>}
    {sprint.state === 'closed' && <Panel title="Retrospective">
      <Feedback error={missingRetro ? null : retrospective.error} loading={retrospective.isPending}>
        {retrospective.data?.entries.map(entry => <div className="data-row" key={entry.id}><Typography>{entry.text || entry.title}</Typography><Status value={entry.kind} /></div>)}
        {missingRetro && !manages && <Typography color="text.secondary">No retrospective has been published.</Typography>}
        {missingRetro && manages && <Stack component="form" spacing={2} onSubmit={event => {
          event.preventDefault();
          change.mutate(() => write(`${path}/retrospective`, 'POST', {
            observations: observation.trim() ? [observation.trim()] : [],
            actions: action.trim() ? [{ title: action.trim() }] : [],
          }));
        }}>
          <TextField label="Observation" value={observation} onChange={event => setObservation(event.target.value)} />
          <TextField label="Follow-up action" value={action} onChange={event => setAction(event.target.value)} />
          <Button type="submit" variant="contained" disabled={change.isPending || (!observation.trim() && !action.trim())}>Publish retrospective</Button>
        </Stack>}
      </Feedback>
    </Panel>}
  </Stack>;
}

export default function NativeSprints({ actor, project, manages }: { actor: Actor; project: Project; manages: boolean }) {
  const path = `/projects/${project.id}/sprints`;
  const records = useList<Sprint>(path);
  const [selected, setSelected] = useState('');
  const [name, setName] = useState('');
  const [start, setStart] = useState(businessDate(project.timezone));
  const [end, setEnd] = useState(businessDate(project.timezone));
  const change = useChange();
  const selectedSprint = records.data?.find(row => row.id === selected) || records.data?.[0];

  return <Stack spacing={2}>
    {manages && <Panel title="Plan a sprint">
      {change.error && <Alert severity="error">{change.error.message}</Alert>}
      <Stack component="form" direction={{ xs: 'column', lg: 'row' }} spacing={2} onSubmit={event => {
        event.preventDefault();
        change.mutate(async () => {
          const created = await write<Sprint>(path, 'POST', { name: name.trim(), start_date: start, end_date: end });
          setSelected(created.id); setName('');
        });
      }}>
        <TextField required label="Sprint name" value={name} onChange={event => setName(event.target.value)} />
        <TextField required label="Start date" type="date" value={start} onChange={event => setStart(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
        <TextField required label="End date" type="date" value={end} onChange={event => setEnd(event.target.value)} slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: start } }} />
        <Button type="submit" variant="contained" disabled={change.isPending || !name.trim() || end < start}>Create sprint</Button>
      </Stack>
    </Panel>}
    <Feedback error={records.error} loading={records.isPending}>
      {selectedSprint ? <>
        <TextField select label="Sprint" value={selectedSprint.id} onChange={event => setSelected(event.target.value)} sx={{ maxWidth: 350 }}>
          {records.data?.map(row => <MenuItem key={row.id} value={row.id}>{row.name}</MenuItem>)}
        </TextField>
        <SprintDetails key={selectedSprint.id} sprint={selectedSprint} project={project} actor={actor} manages={manages} />
      </> : <Alert severity="info">No sprints have been planned for this project.</Alert>}
    </Feedback>
  </Stack>;
}
