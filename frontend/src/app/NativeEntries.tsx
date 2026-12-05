import { Alert, Button, Checkbox, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { write } from '../api/client';
import { type Actor, type Membership, type Project, type Sprint, type WorkItem, businessDate, can, display, Feedback, Panel, Status, useChange, useList, useRecord } from './native';

type Entry = { id: string; user_id: string; kind: string; state: string; business_date: string; minutes: number | null; notes: string | null; version: number; project_id: string | null };
type Policy = { revision: number; enabled: boolean; local_time: string | null };

function PolicyForm({ policy, path }: { policy: Policy; path: string }) {
  const [enabled, setEnabled] = useState(policy.enabled);
  const [time, setTime] = useState(policy.local_time || '18:00');
  const change = useChange();

  return <Stack component="form" spacing={2} onSubmit={event => {
    event.preventDefault();
    change.mutate(() => write(path, 'PUT', { revision: policy.revision, enabled, local_time: time }));
  }}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <FormControlLabel label="Enable project check-in reminders" control={<Checkbox checked={enabled} onChange={event => setEnabled(event.target.checked)} />} />
    <TextField type="time" label="Project-local time" value={time} onChange={event => setTime(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} required sx={{ maxWidth: 220 }} />
    <Button type="submit" variant="contained" sx={{ alignSelf: 'flex-start' }} disabled={change.isPending}>Save reminder</Button>
  </Stack>;
}

function CheckinPolicy({ project }: { project: Project }) {
  const path = `/projects/${project.id}/checkin-policy`;
  const policy = useRecord<Policy>(path);
  return <Panel title="Check-in reminders"><Feedback error={policy.error} loading={policy.isPending}>
    {policy.data && <PolicyForm key={policy.data.revision} policy={policy.data} path={path} />}
  </Feedback></Panel>;
}

function EntryForm({ project, manages }: { project?: Project; manages: boolean }) {
  const [kind, setKind] = useState(project ? 'worklog' : 'leave');
  const [date, setDate] = useState(businessDate(project?.timezone));
  const [minutes, setMinutes] = useState('60');
  const [notes, setNotes] = useState('');
  const [item, setItem] = useState('');
  const [sprint, setSprint] = useState('');
  const [companyLeave, setCompanyLeave] = useState(false);
  const change = useChange();
  const items = useList<WorkItem>(`/projects/${project?.id}/work-items`, !!project);
  const sprints = useList<Sprint>(`/projects/${project?.id}/sprints`, !!project);
  const projectScoped = !!project && !(kind === 'leave' && companyLeave);

  return <Panel title="Submit work entry">
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => {
      event.preventDefault();
      change.mutate(async () => {
        await write('/work-entries', 'POST', { kind, business_date: date, notes: notes.trim() || null,
          minutes: kind === 'checkin' ? null : Number(minutes),
          project_id: projectScoped ? project?.id : null,
          item_id: projectScoped && kind === 'worklog' ? item || null : null,
          sprint_id: projectScoped && ['worklog', 'allocation'].includes(kind) ? sprint || null : null,
        });
        setNotes('');
      });
    }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField select label="Type" value={kind} onChange={event => { setKind(event.target.value); setItem(''); setSprint(''); }} sx={{ minWidth: 160 }}>
          <MenuItem value="leave">Leave</MenuItem>
          {project && [<MenuItem key="worklog" value="worklog">Worklog</MenuItem>, <MenuItem key="checkin" value="checkin">Check-in</MenuItem>, manages && <MenuItem key="allocation" value="allocation">Allocation</MenuItem>]}
        </TextField>
        <TextField type="date" label="Business date" value={date} onChange={event => setDate(event.target.value)} required slotProps={{ inputLabel: { shrink: true } }} />
        {kind !== 'checkin' && <TextField type="number" label="Minutes" value={minutes} onChange={event => setMinutes(event.target.value)} required slotProps={{ htmlInput: { min: 0, max: 1440 } }} />}
      </Stack>
      {kind === 'leave' && project && <FormControlLabel label="Company-wide leave" control={<Checkbox checked={companyLeave} onChange={event => setCompanyLeave(event.target.checked)} />} />}
      {projectScoped && ['worklog', 'allocation'].includes(kind) && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField select label="Sprint" value={sprint} onChange={event => setSprint(event.target.value)} required={kind === 'allocation'} sx={{ minWidth: 175 }}>
          <MenuItem value="">Select a sprint</MenuItem>{sprints.data?.filter(row => row.state !== 'closed').map(row => <MenuItem key={row.id} value={row.id}>{row.name}</MenuItem>)}
        </TextField>
        {kind === 'worklog' && <TextField select label="Work item" value={item} onChange={event => setItem(event.target.value)} sx={{ minWidth: 175 }}>
          <MenuItem value="">Select an item</MenuItem>{items.data?.map(row => <MenuItem key={row.id} value={row.id}>{row.title}</MenuItem>)}
        </TextField>}
      </Stack>}
      <TextField label={kind === 'checkin' ? 'Check-in notes' : 'Notes'} multiline minRows={2} value={notes} onChange={event => setNotes(event.target.value)} />
      <Button type="submit" variant="contained" disabled={change.isPending || (kind === 'allocation' && !sprint)} sx={{ alignSelf: 'flex-start' }}>Submit entry</Button>
    </Stack>
  </Panel>;
}

export function NativeEntries({ actor, project, members, manages, ownOnly = false }: { actor: Actor; project?: Project; members: Membership[]; manages: boolean; ownOnly?: boolean }) {
  const records = useList<Entry>('/work-entries');
  const change = useChange();
  const visible = records.data?.filter(row => (!ownOnly || row.user_id === actor.userId) && (!project || !row.project_id || row.project_id === project.id));
  return <Stack spacing={2}>
    {can(actor, 'work.write') && <EntryForm key={project?.id || 'company'} project={project} manages={manages} />}
    {project && manages && <CheckinPolicy project={project} />}
    <Panel title="Work entry history">
      {change.error && <Alert severity="error">{change.error.message}</Alert>}
      <Feedback error={records.error} loading={records.isPending}>
        {!visible?.length && <Typography color="text.secondary">No work entries to display.</Typography>}
        {visible?.map(row => {
          const approve = row.state === 'submitted' && row.user_id !== actor.userId && can(actor, 'work.approve') && (row.project_id ? manages : actor.roles.includes('ADMIN'));
          const cancelLeave = row.kind === 'leave' && row.user_id === actor.userId && ['submitted', 'approved'].includes(row.state);
          const name = members.find(member => member.user_id === row.user_id)?.display_name || (row.user_id === actor.userId ? actor.name : row.user_id);
          return <div className="data-row" key={row.id}><div>
            <Typography variant="subtitle2">{display(row.kind)} · {row.business_date}</Typography>
            <Typography variant="body2">{name}{row.minutes != null && ` · ${row.minutes} min`}</Typography>
            {row.notes && <Typography sx={{ whiteSpace: 'pre-wrap' }}>{row.notes}</Typography>}
          </div><Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems="center">
            <Status value={row.state} />
            {cancelLeave && <Button size="small" disabled={change.isPending} onClick={() => change.mutate(() => write(`/work-entries/${row.id}/cancel`, 'PATCH', { version: row.version }))}>Cancel leave</Button>}
            {approve && ['approved', 'rejected'].map(state => <Button size="small" key={state} disabled={change.isPending} onClick={() => change.mutate(() => write(`/work-entries/${row.id}/decision`, 'PATCH', { state, version: row.version }))}>{state === 'approved' ? 'Approve' : 'Reject'}</Button>)}
          </Stack></div>;
        })}
      </Feedback>
    </Panel>
  </Stack>;
}

type Notification = { id: string; subject: string; content: string; scheduled_at: string; read_at: string | null };

export function NativeNotifications() {
  const notifications = useList<Notification>('/notifications');
  const change = useChange();
  return <Panel title="Inbox">
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Feedback error={notifications.error} loading={notifications.isPending}>
      {!notifications.data?.length && <Typography color="text.secondary">No notifications yet.</Typography>}
      {notifications.data?.map(row => <div className="data-row" key={row.id}><div>
        <Typography variant="subtitle2">{row.subject}</Typography><Typography>{row.content}</Typography>
        <Typography variant="body2" color="text.secondary">{new Date(row.scheduled_at).toLocaleString()}</Typography>
      </div>{row.read_at ? <Status value="read" /> : <Button disabled={change.isPending} onClick={() => change.mutate(() => write(`/notifications/${row.id}/read`, 'PATCH'))}>Mark as read</Button>}</div>)}
    </Feedback>
  </Panel>;
}

type Evidence = {
  id: string; source_kind: string; source_id: string; source_revision: number;
  occurred_at: string; content: { kind?: string; business_date?: string; minutes?: number };
};

export function NativeEvidence({ project }: { project?: Project }) {
  const records = useList<Evidence>(project ? `/evidence?project_id=${project.id}` : '/evidence');
  return <Panel title="Approved work evidence">
    <Feedback error={records.error} loading={records.isPending}>
      {!records.data?.length && <Typography color="text.secondary">No evidence records are available.</Typography>}
      {records.data?.map(record => <div className="data-row" key={record.id}><div>
        <Typography variant="subtitle2">{display(record.content.kind || record.source_kind)}</Typography>
        <Typography variant="body2">{record.content.business_date || new Date(record.occurred_at).toLocaleDateString()}{record.content.minutes != null && ` · ${record.content.minutes} min`}</Typography>
      </div><Typography variant="body2" color="text.secondary">Revision {record.source_revision}</Typography></div>)}
    </Feedback>
  </Panel>;
}
