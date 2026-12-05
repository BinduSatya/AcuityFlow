import { Alert, Button, Checkbox, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { useLocation } from 'react-router-dom';
import { write } from '../api/client';
import { type Actor, type Membership, type Project, type Sprint, type WorkItem, businessDate, can, display, EmptyState, Feedback, Panel, Segmented, Status, statusTone, tone, type Tone, useChange, useList, useRecord } from './native';
import AccessTimeRoundedIcon from '@mui/icons-material/AccessTimeRounded';
import BeachAccessOutlinedIcon from '@mui/icons-material/BeachAccessOutlined';
import CalendarMonthOutlinedIcon from '@mui/icons-material/CalendarMonthOutlined';
import EditNoteRoundedIcon from '@mui/icons-material/EditNoteRounded';
import FactCheckOutlinedIcon from '@mui/icons-material/FactCheckOutlined';
import HowToRegOutlinedIcon from '@mui/icons-material/HowToRegOutlined';
import MarkEmailReadOutlinedIcon from '@mui/icons-material/MarkEmailReadOutlined';
import NotificationsNoneOutlinedIcon from '@mui/icons-material/NotificationsNoneOutlined';
import PieChartOutlineRoundedIcon from '@mui/icons-material/PieChartOutlineRounded';
import SettingsOutlinedIcon from '@mui/icons-material/SettingsOutlined';
import WorkHistoryOutlinedIcon from '@mui/icons-material/WorkHistoryOutlined';
import type { ComponentType } from 'react';

const kindMeta: Record<string, { icon: ComponentType; tone: Tone; label: string }> = {
  worklog: { icon: AccessTimeRoundedIcon, tone: 'indigo', label: 'Worklog' },
  checkin: { icon: EditNoteRoundedIcon, tone: 'cyan', label: 'Check-in' },
  leave: { icon: BeachAccessOutlinedIcon, tone: 'amber', label: 'Leave' },
  attendance: { icon: HowToRegOutlinedIcon, tone: 'emerald', label: 'Attendance' },
  allocation: { icon: PieChartOutlineRoundedIcon, tone: 'violet', label: 'Allocation' },
};
const metaFor = (kind: string) => kindMeta[kind] || { icon: WorkHistoryOutlinedIcon, tone: 'slate' as Tone, label: display(kind) };

type Entry = { id: string; user_id: string; kind: string; state: string; business_date: string; minutes: number | null; notes: string | null; version: number; project_id: string | null; details: Record<string, string | null> };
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
  return <details className="disclosure"><summary>Check-in reminders</summary><div style={{ padding: '4px 16px 16px' }}><Feedback error={policy.error} loading={policy.isPending}>
    {policy.data && <PolicyForm key={policy.data.revision} policy={policy.data} path={path} />}
  </Feedback></div></details>;
}

function EntryForm({ project, manages, members, initialKind }: { project?: Project; manages: boolean; members: Membership[]; initialKind?: string }) {
  const allowedKinds = project ? ['worklog', 'checkin', 'leave', 'attendance'] : ['leave', 'attendance'];
  const [kind, setKind] = useState(initialKind && allowedKinds.includes(initialKind) ? initialKind : project ? 'worklog' : 'leave');
  const [date, setDate] = useState(businessDate(project?.timezone));
  const [minutes, setMinutes] = useState('60');
  const [notes, setNotes] = useState('');
  const [item, setItem] = useState('');
  const [sprint, setSprint] = useState('');
  const [companyLeave, setCompanyLeave] = useState(false);
  const [completed,setCompleted] = useState('');
  const [planned,setPlanned] = useState('');
  const [blockers,setBlockers] = useState('');
  const [attendance,setAttendance] = useState('present');
  const [allocation,setAllocation] = useState('meeting');
  const [leaveKind,setLeaveKind] = useState('planned');
  const [employee,setEmployee] = useState('');
  const change = useChange();
  const items = useList<WorkItem>(`/projects/${project?.id}/work-items`, !!project);
  const sprints = useList<Sprint>(`/projects/${project?.id}/sprints`, !!project);
  const projectScoped = !!project && !(kind === 'leave' && companyLeave);
  const optionLoading = !!project && ((kind === 'worklog' && (items.isPending || sprints.isPending)) || (kind === 'allocation' && sprints.isPending));
  const optionError = kind === 'worklog' ? items.error || sprints.error : kind === 'allocation' ? sprints.error : null;

  return <Panel title="New entry" subtitle="Choose what you want to record, fill in the details and submit for approval." icon={EditNoteRoundedIcon} collapsible>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => {
      event.preventDefault();
      change.mutate(async () => {
        await write('/work-entries', 'POST', { kind, business_date: date, notes: notes.trim() || null,
          minutes: ['checkin','attendance'].includes(kind) ? null : Number(minutes),
          ...(kind === 'checkin' ? { completed, planned, blockers } : {}),
          ...(kind === 'attendance' ? { attendance } : {}),
          ...(kind === 'leave' ? { leave_kind:leaveKind } : {}),
          ...(kind === 'allocation' ? { allocation_kind:allocation, employee_id:employee || null } : {}),
          project_id: projectScoped ? project?.id : null,
          item_id: projectScoped && kind === 'worklog' ? item || null : null,
          sprint_id: projectScoped && ['worklog', 'allocation'].includes(kind) ? sprint || null : null,
        });
        setNotes(''); setCompleted(''); setPlanned(''); setBlockers('');
      });
    }}>
      <Segmented label="Entry type" value={kind} onChange={value => { setKind(value); setItem(''); setSprint(''); }} options={[
        ...(project ? ['worklog', 'checkin'] : []), 'leave', 'attendance', ...(project && manages ? ['allocation'] : []),
      ].map(value => ({ value, label: metaFor(value).label }))} />
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField type="date" label="Business date" value={date} onChange={event => setDate(event.target.value)} required slotProps={{ inputLabel: { shrink: true } }} />
        {!['checkin','attendance'].includes(kind) && <TextField type="number" label="Minutes" value={minutes} onChange={event => setMinutes(event.target.value)} required slotProps={{ htmlInput: { min: 0, max: 1440 } }} />}
      </Stack>
      {kind === 'leave' && <TextField select label="Leave type" value={leaveKind} onChange={event => setLeaveKind(event.target.value)}>
        <MenuItem value="planned">Planned leave</MenuItem><MenuItem value="unplanned">Unplanned leave</MenuItem>
      </TextField>}
      {kind === 'leave' && project && <FormControlLabel label="Company-wide leave" control={<Checkbox checked={companyLeave} onChange={event => setCompanyLeave(event.target.checked)} />} />}
      {projectScoped && ['worklog', 'allocation'].includes(kind) && <Feedback error={optionError} loading={optionLoading} variant="entries" onRetry={() => { void items.refetch(); void sprints.refetch(); }}><Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField select label="Sprint" value={sprint} onChange={event => setSprint(event.target.value)} required={kind === 'allocation'} sx={{ minWidth: 175 }}>
          <MenuItem value="">Select a sprint</MenuItem>{sprints.data?.filter(row => row.state !== 'closed').map(row => <MenuItem key={row.id} value={row.id}>{row.name}</MenuItem>)}
        </TextField>
        {kind === 'worklog' && <TextField select label="Work item" value={item} onChange={event => setItem(event.target.value)} sx={{ minWidth: 175 }}>
          <MenuItem value="">Select an item</MenuItem>{items.data?.map(row => <MenuItem key={row.id} value={row.id}>{row.title}</MenuItem>)}
        </TextField>}
      </Stack></Feedback>}
      {kind === 'checkin' && <>
        <TextField label="Completed work" multiline value={completed} onChange={event => setCompleted(event.target.value)} />
        <TextField label="Planned work" multiline value={planned} onChange={event => setPlanned(event.target.value)} />
        <TextField label="Blockers" multiline value={blockers} onChange={event => setBlockers(event.target.value)} />
      </>}
      {kind === 'attendance' && <TextField select label="Presence" value={attendance} onChange={event => setAttendance(event.target.value)}>
        {['present','remote','absent'].map(value => <MenuItem key={value} value={value}>{display(value)}</MenuItem>)}
      </TextField>}
      {kind === 'allocation' && <Stack direction="row" gap={1}>
        <TextField select label="Activity" value={allocation} onChange={event => setAllocation(event.target.value)} sx={{minWidth:150}}>
          {['meeting','training','other'].map(value => <MenuItem key={value} value={value}>{display(value)}</MenuItem>)}
        </TextField>
        <TextField select label="Employee" value={employee} onChange={event => setEmployee(event.target.value)} sx={{minWidth:170}}><MenuItem value="">Myself</MenuItem>
          {members.map(value => <MenuItem key={value.id} value={value.user_id}>{value.display_name}</MenuItem>)}
        </TextField>
      </Stack>}
      <TextField label={kind === 'checkin' ? 'Check-in notes' : 'Notes'} multiline minRows={2} value={notes} onChange={event => setNotes(event.target.value)} />
      <Button type="submit" variant="contained" disabled={change.isPending || optionLoading || !!optionError || (kind === 'allocation' && !sprint)} sx={{ alignSelf: 'flex-start' }}>Submit entry</Button>
    </Stack>
  </Panel>;
}

type Calendar = { weekdays: number[]; holidays: string[]; daily_minutes: number; overrides: Record<string, number>; effective_date?: string };

function CalendarForm({ project, company }: { project: Project; company: boolean }) {
  const path = `/projects/${project.id}/work-calendar`;
  const record = useRecord<Calendar>(company ? '/work-calendar' : path);
  return <Feedback error={record.error} loading={record.isPending}>
    {record.data && <CalendarRevision key={JSON.stringify(record.data)} path={company ? '/work-calendar' : path} today={businessDate(project.timezone)} calendar={record.data} />}
  </Feedback>;
}

function CalendarRevision({ path, today, calendar }: { path: string; today: string; calendar: Calendar }) {
  const [effective,setEffective] = useState(today);
  const [weekdays,setWeekdays] = useState(calendar.weekdays);
  const [minutes,setMinutes] = useState(calendar.daily_minutes);
  const [holidays,setHolidays] = useState(calendar.holidays.join(', '));
  const [overrides,setOverrides] = useState(Object.entries(calendar.overrides).map(([day,value]) => `${day}=${value}`).join('\n'));
  const change = useChange();
  return <Stack component="form" gap={1} onSubmit={event => {
    event.preventDefault();
    change.mutate(async () => {
      const entries = overrides.split('\n').map(line => line.trim()).filter(Boolean).map(line => line.split('='));
      if (entries.some(([day,value,extra]) => !/^\d{4}-\d{2}-\d{2}$/.test(day) || !/^\d+$/.test(value || '') || Number(value)>1440 || extra !== undefined))
        throw new Error('Use YYYY-MM-DD=minutes for each override.');
      await write(path,'POST',{ effective_date:effective, weekdays, daily_minutes:minutes,
        holidays:holidays.split(',').map(value => value.trim()).filter(Boolean), overrides:Object.fromEntries(entries.map(([day,value]) => [day,Number(value)])) });
    });
  }}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack direction="row" gap={1}><TextField label="Effective date" type="date" required value={effective} onChange={event => setEffective(event.target.value)} slotProps={{inputLabel:{shrink:true}}} />
      <TextField label="Working minutes per day" type="number" required value={minutes} onChange={event => setMinutes(Number(event.target.value))} slotProps={{htmlInput:{min:0,max:1440}}} /></Stack>
    <Stack direction="row" flexWrap="wrap">{['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map((day,index) => <FormControlLabel key={day} label={day} control={<Checkbox checked={weekdays.includes(index+1)} onChange={event => setWeekdays(event.target.checked ? [...weekdays,index+1] : weekdays.filter(value => value !== index+1))} />} />)}</Stack>
    <TextField label="Holidays" helperText="Comma-separated dates in YYYY-MM-DD format" value={holidays} onChange={event => setHolidays(event.target.value)} />
    <TextField multiline label="Working-time exceptions" helperText="One YYYY-MM-DD=minutes entry per line. Use 0 for a day off." value={overrides} onChange={event => setOverrides(event.target.value)} />
    <Button type="submit" disabled={!weekdays.length || change.isPending}>Save calendar revision</Button>
  </Stack>;
}

type EntryChange = { id: string; event_type: string; actor_name: string; occurred_at: string; reason: string | null; before_data: Partial<Entry>; after_data: Partial<Entry> };
function EntryActions({ entry, canApprove, canCorrect, canEditLeave }: { entry: Entry; canApprove: boolean; canCorrect: boolean; canEditLeave: boolean }) {
  const [editingLeave,setEditingLeave] = useState(false);
  const [leaveType,setLeaveType] = useState(entry.details?.leave_kind || 'planned');
  const [show,setShow] = useState(false);
  const [reject,setReject] = useState(false);
  const [reason,setReason] = useState('');
  const [date,setDate] = useState(entry.business_date);
  const [minutes,setMinutes] = useState(String(entry.minutes ?? 0));
  const [notes,setNotes] = useState(entry.notes || '');
  const path = `/work-entries/${entry.id}`;
  const history = useList<EntryChange>(`${path}/history`,show);
  const change = useChange();
  return <Stack gap={1} sx={{ mt: 1 }}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack direction="row" gap={1} flexWrap="wrap">
      {canApprove && <Button size="small" variant="contained" color="success" disabled={change.isPending} onClick={() => change.mutate(() => write(`${path}/decision`,'PATCH',{state:'approved',version:entry.version}))}>Approve</Button>}
      {canApprove && <Button size="small" variant="outlined" color="error" disabled={change.isPending} onClick={() => setReject(!reject)}>Reject</Button>}
      {canEditLeave && <Button size="small" onClick={() => setEditingLeave(!editingLeave)}>Edit leave</Button>}
      <Button size="small" color="inherit" sx={{ color: 'text.secondary' }} onClick={() => setShow(!show)}>{show ? 'Hide changes' : 'Change history'}</Button>
    </Stack>
    {show && <Feedback error={history.error} loading={history.isPending}>{history.data?.map(v => <Typography key={v.id} variant="body2" color="text.secondary">
      {display(v.event_type)} · {v.actor_name} · {new Date(v.occurred_at).toLocaleString()}{v.reason && ` · ${v.reason}`}
      {v.before_data.minutes != null && v.before_data.minutes !== v.after_data.minutes && ` · ${v.before_data.minutes} → ${v.after_data.minutes} min`}
      {v.before_data.business_date && v.before_data.business_date !== v.after_data.business_date && ` · ${v.before_data.business_date} → ${v.after_data.business_date}`}
    </Typography>)}</Feedback>}
    {canApprove && reject && <Stack gap={1}><TextField label="Rejection reason" value={reason} onChange={event => setReason(event.target.value)} />
      <Button disabled={!reason.trim() || change.isPending} onClick={() => change.mutate(() => write(`${path}/decision`,'PATCH',{state:'rejected',version:entry.version,reason}))}>Confirm rejection</Button></Stack>}
    {canEditLeave && editingLeave && <Stack component="form" gap={1} onSubmit={event => {
      event.preventDefault(); change.mutate(() => write(`${path}/leave`,'PATCH',{version:entry.version,business_date:date,minutes:Number(minutes),leave_kind:leaveType}));
    }}>
      <TextField select label="Leave type" value={leaveType} onChange={event => setLeaveType(event.target.value)}>
        <MenuItem value="planned">Planned</MenuItem><MenuItem value="unplanned">Unplanned</MenuItem>
      </TextField>
      <TextField type="date" label="Leave date" required value={date} onChange={event => setDate(event.target.value)} slotProps={{inputLabel:{shrink:true}}} />
      <TextField type="number" label="Leave minutes" required value={minutes} onChange={event => setMinutes(event.target.value)} slotProps={{htmlInput:{min:1,max:1440}}} />
      <Button type="submit" disabled={change.isPending}>Save and resubmit leave</Button>
    </Stack>}
    {canCorrect && <Stack component="form" gap={1} onSubmit={event => {
      event.preventDefault(); change.mutate(() => write(`${path}/resubmit`,'POST',{version:entry.version,business_date:date,minutes:Number(minutes),notes}));
    }}>
      <Typography variant="subtitle2">Correct and resubmit</Typography>
      <TextField size="small" label="Corrected date" type="date" required value={date} onChange={event => setDate(event.target.value)} slotProps={{inputLabel:{shrink:true}}} />
      <TextField label="Corrected minutes" type="number" required value={minutes} onChange={event => setMinutes(event.target.value)} slotProps={{htmlInput:{min:0,max:1440}}} />
      <TextField label="Corrected description" multiline required value={notes} onChange={event => setNotes(event.target.value)} />
      <Button type="submit" disabled={change.isPending || !notes.trim()}>Resubmit worklog</Button>
    </Stack>}
  </Stack>;
}

export function NativeEntries({ actor, project, members, manages, ownOnly = false }: { actor: Actor; project?: Project; members: Membership[]; manages: boolean; ownOnly?: boolean }) {
  const location = useLocation();
  const requestedKind = new URLSearchParams(location.search).get('kind') || '';
  const records = useList<Entry>('/work-entries');
  const leaveChange = useChange();
  const [stateFilter, setStateFilter] = useState('all');
  const visible = records.data?.filter(row => (!ownOnly || row.user_id === actor.userId) && (!project || !row.project_id || row.project_id === project.id));
  const filtered = visible?.filter(row => stateFilter === 'all' || row.state === stateFilter);
  return <Stack spacing={3}>
    {can(actor, 'work.write') && <EntryForm key={`${project?.id || 'company'}-${requestedKind}`} project={project} manages={manages} members={members} initialKind={requestedKind} />}
    {project && manages && <Panel title="Project settings" subtitle="Check-in reminders and business calendars" icon={SettingsOutlinedIcon} collapsible defaultOpen={false}>
      <CheckinPolicy project={project} />
      <details className="disclosure"><summary><CalendarMonthOutlinedIcon fontSize="small" />Project calendar</summary><div style={{ padding: '4px 16px 16px' }}><CalendarForm project={project} company={false} /></div></details>
      {actor.roles.includes('ADMIN') && <details className="disclosure"><summary><CalendarMonthOutlinedIcon fontSize="small" />Company calendar</summary><div style={{ padding: '4px 16px 16px' }}><CalendarForm project={project} company /></div></details>}
    </Panel>}
    <Panel title={ownOnly ? 'My entries' : 'Entry history'} subtitle="Filter by approval state to find what you need." icon={WorkHistoryOutlinedIcon} badge={filtered?.length}
      action={<Segmented label="Filter by state" value={stateFilter} onChange={setStateFilter} options={['all', 'submitted', 'approved', 'rejected'].map(value => ({
        value, label: value === 'all' ? 'All' : display(value), count: value === 'all' ? visible?.length : visible?.filter(row => row.state === value).length,
      }))} />}>
      <Feedback error={records.error} loading={records.isPending} variant="entries" onRetry={() => { void records.refetch(); }}>
        {!filtered?.length && <EmptyState icon={WorkHistoryOutlinedIcon} title={stateFilter === 'all' ? 'No work entries yet' : `No ${stateFilter} entries`}>Entries you and your team submit will appear here.</EmptyState>}
        {!!filtered?.length && <div className="table-scroll" role="region" aria-label="Work entry history" tabIndex={0}><table className="workspace-table entries-table">
          <thead><tr><th scope="col">Business date</th><th scope="col">Type</th><th scope="col">Contributor</th><th scope="col">Summary</th><th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
          <tbody>{filtered.map(row => {
          const approve = row.state === 'submitted' && row.user_id !== actor.userId && can(actor, 'work.approve') && (row.project_id ? manages : actor.roles.includes('ADMIN'));
          const cancelLeave = row.kind === 'leave' && row.user_id === actor.userId && ['submitted', 'approved'].includes(row.state);
          const name = members.find(member => member.user_id === row.user_id)?.display_name || (row.user_id === actor.userId ? actor.name : row.user_id);
          const meta = metaFor(row.kind);
          return <tr key={row.id}>
            <td className="num">{row.business_date}</td>
            <td><span className="entry-type"><span className="row-icon" style={tone(meta.tone)} aria-hidden="true"><meta.icon /></span>{meta.label}</span></td>
            <td>{name}</td>
            <td>{row.minutes != null ? `${row.minutes} min` : meta.label}
              {(row.notes || Object.values(row.details || {}).some(Boolean)) && <details className="entry-inline-detail"><summary>View details</summary>
                {Object.entries(row.details || {}).filter(([, value]) => value).map(([key, value]) => <Typography variant="body2" key={key}><strong>{display(key)}:</strong> {value}</Typography>)}
                {row.notes && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{row.notes}</Typography>}
              </details>}
            </td>
            <td><Status value={row.state} /></td>
            <td><Stack spacing={1} alignItems="flex-start">
              {cancelLeave && <Button size="small" color="warning" disabled={leaveChange.isPending} onClick={() => leaveChange.mutate(() => write(`/work-entries/${row.id}/cancel`, 'PATCH', { version: row.version }))}>Cancel leave</Button>}
              <details className="entry-inline-detail"><summary>{approve ? 'Review entry' : 'Actions & history'}</summary>
                <EntryActions key={row.version} entry={row} canEditLeave={row.kind === 'leave' && ['submitted','approved','rejected'].includes(row.state) && (row.user_id === actor.userId || (row.project_id ? manages : actor.roles.includes('ADMIN')))} canApprove={approve} canCorrect={row.kind === 'worklog' && row.state === 'rejected' && row.user_id === actor.userId && can(actor,'work.write')} />
              </details>
            </Stack></td>
          </tr>;
        })}</tbody></table></div>}
      </Feedback>
    </Panel>
  </Stack>;
}

type Notification = { id: string; subject: string; content: string; scheduled_at: string; read_at: string | null };

export function NativeNotifications() {
  const notifications = useList<Notification>('/notifications');
  const change = useChange();
  const [filter, setFilter] = useState('unread');
  const unread = notifications.data?.filter(row => !row.read_at) || [];
  const shown = filter === 'unread' ? unread : notifications.data || [];
  return <Panel title="Inbox" subtitle="Reminders and updates sent to you" icon={NotificationsNoneOutlinedIcon} badge={unread.length ? `${unread.length} new` : undefined}
    action={<Segmented label="Inbox filter" value={filter} onChange={setFilter} options={[{ value: 'unread', label: 'Unread', count: unread.length }, { value: 'all', label: 'All', count: notifications.data?.length }]} />}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Feedback error={notifications.error} loading={notifications.isPending} variant="entries" onRetry={() => { void notifications.refetch(); }}>
      {!shown.length && <EmptyState icon={MarkEmailReadOutlinedIcon} title={filter === 'unread' ? 'No unread notifications' : 'No notifications yet'}>{filter === 'unread' ? 'New notifications will appear here.' : 'Notifications will appear here.'}</EmptyState>}
      <div className="list">{shown.map(row => <div className="list-row align-top" key={row.id}>
        <span className="row-icon" style={tone(row.read_at ? 'slate' : 'indigo')}><NotificationsNoneOutlinedIcon /></span>
        <div className="grow">
          <div className="title wrap" style={{ fontWeight: row.read_at ? 500 : 650 }}>{row.subject}</div>
          <Typography variant="body2" sx={{ mt: .5, whiteSpace: 'pre-wrap' }}>{row.content}</Typography>
          <Typography variant="caption" color="text.secondary">{new Date(row.scheduled_at).toLocaleString()}</Typography>
        </div>
        {row.read_at ? <Status value="read" /> : <Button size="small" disabled={change.isPending} onClick={() => change.mutate(() => write(`/notifications/${row.id}/read`, 'PATCH'))}>Mark as read</Button>}
      </div>)}</div>
    </Feedback>
  </Panel>;
}

type Evidence = {
  id: string; source_kind: string; source_id: string; source_revision: number;
  occurred_at: string; content: { kind?: string; business_date?: string; minutes?: number };
};

export function NativeEvidence({ project }: { project?: Project }) {
  const records = useList<Evidence>(project ? `/evidence?project_id=${project.id}` : '/evidence');
  const [kind, setKind] = useState('all');
  const day = (record: Evidence) => record.content.business_date || new Date(record.occurred_at).toLocaleDateString('en-CA');
  const kinds = [...new Set(records.data?.map(record => record.content.kind || record.source_kind) || [])];
  const shown = (records.data || []).filter(record => kind === 'all' || (record.content.kind || record.source_kind) === kind).sort((a, b) => day(b).localeCompare(day(a)));
  const totalMinutes = shown.reduce((sum, record) => sum + (record.content.minutes || 0), 0);
  return <Panel title="Approved work evidence" subtitle={records.isPending ? 'Loading approved work evidence' : records.error ? 'Evidence unavailable' : `${shown.length} records${totalMinutes ? ` · ${Math.round(totalMinutes / 6) / 10} h logged` : ''}, newest first`} icon={FactCheckOutlinedIcon}
    action={kinds.length > 1 ? <Segmented label="Record type" value={kind} onChange={setKind} options={[{ value: 'all', label: 'All' }, ...kinds.map(value => ({ value, label: metaFor(value).label }))]} /> : undefined}>
    <Feedback error={records.error} loading={records.isPending} variant="evidence" onRetry={() => { void records.refetch(); }}>
      {!shown.length && <EmptyState icon={FactCheckOutlinedIcon} title="No evidence records yet">Approved worklogs and other entries are recorded here as an audit trail.</EmptyState>}
      {!!shown.length && <div className="timeline">{shown.map((record, index) => {
        const meta = metaFor(record.content.kind || record.source_kind);
        return <div key={record.id}>
          {(index === 0 || day(shown[index - 1]) !== day(record)) && <div className="timeline-day">{day(record)}</div>}
          <details className="evidence-record">
            <summary><span className="row-icon" style={tone(meta.tone)}><meta.icon /></span>
              <span className="grow"><strong className="title">{meta.label}</strong><span className="sub">{record.content.minutes != null ? `${record.content.minutes} min` : display(record.source_kind)}</span></span>
              <span className="pill num">rev {record.source_revision}</span></summary>
            <div className="evidence-record-detail">
              <div><strong>Source</strong><span>{display(record.source_kind)} · {record.source_id}</span></div>
              <div><strong>Recorded</strong><span>{new Intl.DateTimeFormat(undefined, { day: '2-digit', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' }).format(new Date(record.occurred_at))}</span></div>
              {record.content.business_date && <div><strong>Business date</strong><span>{record.content.business_date}</span></div>}
            </div>
          </details>
        </div>;
      })}</div>}
    </Feedback>
  </Panel>;
}
