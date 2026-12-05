import { Alert, Button, Collapse, Drawer, InputAdornment, MenuItem, Stack, TextField, Typography } from '@mui/material';
import DragIndicatorIcon from '@mui/icons-material/DragIndicator';
import { lazy, Suspense, useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ApiError, api, download, write } from '../api/client';
import { type Actor, type Membership, type Project, type Sprint, type WorkItem, type WorkStatus, businessDate, can, display, sprintElapsed, Avatar, EmptyState, Feedback, Panel, Segmented, StatCard, Status, statusTone, tone, useChange, useList, useRecord } from './native';
import AccountTreeOutlinedIcon from '@mui/icons-material/AccountTreeOutlined';
import AddRoundedIcon from '@mui/icons-material/AddRounded';
import CloseRoundedIcon from '@mui/icons-material/CloseRounded';
import AttachFileRoundedIcon from '@mui/icons-material/AttachFileRounded';
import ChatBubbleOutlineRoundedIcon from '@mui/icons-material/ChatBubbleOutlineRounded';
import EditOutlinedIcon from '@mui/icons-material/EditOutlined';
import EventOutlinedIcon from '@mui/icons-material/EventOutlined';
import FileDownloadOutlinedIcon from '@mui/icons-material/FileDownloadOutlined';
import HistoryRoundedIcon from '@mui/icons-material/HistoryRounded';
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined';
import LinkRoundedIcon from '@mui/icons-material/LinkRounded';
import NotesRoundedIcon from '@mui/icons-material/NotesRounded';
import PersonOutlineRoundedIcon from '@mui/icons-material/PersonOutlineRounded';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import TimerOutlinedIcon from '@mui/icons-material/TimerOutlined';
import TuneRoundedIcon from '@mui/icons-material/TuneRounded';
import ArrowForwardRoundedIcon from '@mui/icons-material/ArrowForwardRounded';
import AutorenewRoundedIcon from '@mui/icons-material/AutorenewRounded';
import BlockRoundedIcon from '@mui/icons-material/BlockRounded';
import DonutLargeOutlinedIcon from '@mui/icons-material/DonutLargeOutlined';
import EventAvailableOutlinedIcon from '@mui/icons-material/EventAvailableOutlined';
import EventBusyOutlinedIcon from '@mui/icons-material/EventBusyOutlined';
import ExploreOutlinedIcon from '@mui/icons-material/ExploreOutlined';
import Inventory2OutlinedIcon from '@mui/icons-material/Inventory2Outlined';
import NotificationsNoneOutlinedIcon from '@mui/icons-material/NotificationsNoneOutlined';
import PersonOffOutlinedIcon from '@mui/icons-material/PersonOffOutlined';
import ReportProblemOutlinedIcon from '@mui/icons-material/ReportProblemOutlined';
import TaskAltRoundedIcon from '@mui/icons-material/TaskAltRounded';
import TimelineOutlinedIcon from '@mui/icons-material/TimelineOutlined';
import ViewKanbanOutlinedIcon from '@mui/icons-material/ViewKanbanOutlined';
import WorkHistoryOutlinedIcon from '@mui/icons-material/WorkHistoryOutlined';

const OutboundIssue = lazy(() => import('./NativeGitHub').then(module => ({ default: module.OutboundIssue })));

const priorities = ['low', 'normal', 'high', 'urgent'];
const severities = ['minor', 'moderate', 'major', 'critical'];
type Category = { id: string; name: string };
type Attachment = { id: string; filename: string };
type HistoryEntry = { id: string; event_type: string; actor_name: string | null; occurred_at: string; source: string; before_data: Record<string, unknown>; after_data: Record<string, unknown> };

const states: WorkStatus[] = ['open', 'in_progress', 'blocked', 'done', 'cancelled'];
const priorityTone = (value: string | null) => value === 'urgent' ? 'rose' : value === 'high' ? 'amber' : value === 'normal' ? 'indigo' : 'slate';

export type WorkItemsMode = 'board' | 'list';

export function workItemsUrl(mode: WorkItemsMode, itemId?: string) {
  const path = itemId ? `/work-items/${itemId}` : '/work-items';
  return mode === 'board' ? `${path}?view=board` : path;
}

export function Overview({ project, actor }: { project: Project; actor: Actor }) {
  const work = useList<WorkItem>(`/projects/${project.id}/work-items`);
  const sprints = useList<Sprint>(`/projects/${project.id}/sprints`);
  const [focus, setFocus] = useState<'blocked' | 'overdue' | 'mine'>('blocked');
  const today = businessDate(project.timezone);
  const active = sprints.data?.find(sprint => sprint.state === 'active');
  const upcoming = sprints.data?.filter(sprint => sprint.state === 'planned').sort((a, b) => a.start_date.localeCompare(b.start_date))[0];
  const items = work.data || [];
  const live = items.filter(item => !['done', 'cancelled'].includes(item.status));
  const blocked = live.filter(item => item.status === 'blocked' || item.blocked_by_ids.length > 0);
  const overdue = live.filter(item => item.due_date && item.due_date < today);
  const mine = live.filter(item => item.assignee_ids.includes(actor.userId));
  const done = items.filter(item => item.status === 'done').length;
  const lists = { blocked, overdue, mine };
  const shown = lists[focus];
  const elapsed = active && sprintElapsed(active, today);
  const breakdown = states.map(status => ({ status, count: items.filter(item => item.status === status).length }));

  return <Stack spacing={3}>
    <section className="hero" aria-labelledby="overview-title">
      <div className="hero-grid">
        <div>
          <span className="hero-kicker"><span className="pulse" />{project.name} · {new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })}</span>
          <h2 id="overview-title">{project.name} overview</h2>
          <p>{work.isPending ? 'Loading your project snapshot…' : blocked.length || overdue.length
            ? `${blocked.length} blocked and ${overdue.length} overdue ${blocked.length + overdue.length === 1 ? 'item needs' : 'items need'} attention. You have ${mine.length} open ${mine.length === 1 ? 'item' : 'items'} assigned.`
            : `Nothing is blocked or overdue. You have ${mine.length} open ${mine.length === 1 ? 'item' : 'items'} assigned.`}</p>
          <div className="hero-actions">
            <Link className="hero-btn primary" to="/my-work"><EventAvailableOutlinedIcon />Open My Work</Link>
            <Link className="hero-btn" to="/work-items"><ViewKanbanOutlinedIcon />Board</Link>
            {can(actor, 'work.approve') && <Link className="hero-btn" to="/actions"><NotificationsNoneOutlinedIcon />Action Center</Link>}
          </div>
        </div>
        <div className="hero-panel">
          {active && elapsed ? <>
            <div className="label">Active sprint</div>
            <div className="title">{active.name}</div>
            <div className="meta">{active.start_date} → {active.end_date}</div>
            {active.capacity_rules?.goal && <div className="meta" style={{ marginTop: 8 }}>Goal: {active.capacity_rules.goal}</div>}
            <div className="hero-meter" role="progressbar" aria-label="Sprint time elapsed" aria-valuenow={elapsed.percent} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${elapsed.percent}%` }} /></div>
            <div className="hero-panel-row"><span>{elapsed.percent}% of time elapsed</span><span>{elapsed.daysLeft} {elapsed.daysLeft === 1 ? 'day' : 'days'} left</span></div>
            <Link className="hero-btn" to={`/sprints?sprint=${active.id}`}>View sprint <ArrowForwardRoundedIcon /></Link>
          </> : <>
            <div className="label">Sprint</div>
            <div className="title">No sprint is active</div>
            <div className="meta">{upcoming ? `Next up: ${upcoming.name}, starting ${upcoming.start_date}.` : 'Plan a sprint to start tracking progress.'}</div>
            <Link className="hero-btn" to="/sprints">Go to sprints <ArrowForwardRoundedIcon /></Link>
          </>}
        </div>
      </div>
    </section>

    <Feedback error={work.error || sprints.error} loading={work.isPending || sprints.isPending} variant="overview" onRetry={() => { void work.refetch(); void sprints.refetch(); }}>
      <div className="metric-grid">
        <StatCard label="Total work items" value={items.length} detail={`${done} completed`} icon={Inventory2OutlinedIcon} color="indigo" to="/work-items?view=list" />
        <StatCard label="In progress" value={items.filter(item => item.status === 'in_progress').length} detail="Being worked on now" icon={AutorenewRoundedIcon} color="cyan" to="/work-items?status=in_progress" />
        <StatCard label="Blocked" value={blocked.length} detail="Waiting on something" icon={BlockRoundedIcon} color="rose" to="/work-items?blocked=1" />
        <StatCard label="Overdue" value={overdue.length} detail="Past their due date" icon={EventBusyOutlinedIcon} color="amber" to="/work-items?overdue=1" />
        <StatCard label="Unassigned" value={live.filter(item => !item.assignee_ids.length).length} detail="Open items with no owner" icon={PersonOffOutlinedIcon} color="slate" />
      </div>

      <div className="two-col">
        <Panel title="Needs attention" subtitle="Switch between lists to focus on one thing at a time." icon={ReportProblemOutlinedIcon}
          action={<Segmented label="Attention list" value={focus} onChange={setFocus} options={[
            { value: 'blocked', label: 'Blocked', count: blocked.length }, { value: 'overdue', label: 'Overdue', count: overdue.length }, { value: 'mine', label: 'Mine', count: mine.length },
          ]} />}>
          {shown.length ? <div className="list">{shown.slice(0, 7).map(item => <Link className="list-row" key={item.id} to={`/work-items/${item.id}`}>
            <span className="dot" style={tone(statusTone[item.status] || 'slate')} />
            <span className="grow"><div className="title">{item.title}</div>
              <div className="sub">{[item.due_date && `Due ${item.due_date}`, item.priority && `${display(item.priority)} priority`, item.blocked_by_ids.length > 0 && `Waiting on ${item.blocked_by_ids.length}`].filter(Boolean).join(' · ') || display(item.kind)}</div></span>
            <Status value={item.status} />
          </Link>)}
            {shown.length > 7 && <Button component={Link} to="/work-items?view=list" sx={{ alignSelf: 'flex-start' }} endIcon={<ArrowForwardRoundedIcon />}>See all {shown.length}</Button>}
          </div> : <EmptyState icon={TaskAltRoundedIcon} title={focus === 'mine' ? 'Nothing assigned to you' : `No ${focus} items`}>{focus === 'mine' ? 'Open items assigned to you will appear here.' : 'Nice — this list is clear.'}</EmptyState>}
        </Panel>
        <Stack spacing={2.5}>
          <Panel title="Work by status" subtitle={`${items.length} items in ${project.name}`} icon={DonutLargeOutlinedIcon}>
            <div className="stacked-bar" role="img" aria-label={breakdown.map(row => `${display(row.status)} ${row.count}`).join(', ')}>
              {breakdown.filter(row => row.count).map(row => <span key={row.status} style={{ ...tone(statusTone[row.status]), flex: row.count }} />)}
            </div>
            <div className="legend">{breakdown.map(row => <Link key={row.status} to={`/work-items?status=${row.status}`} aria-label={`Show ${row.count} ${display(row.status).toLowerCase()} work items`}><span className="dot" style={tone(statusTone[row.status])} />{display(row.status)} <b>{row.count}</b></Link>)}</div>
          </Panel>
          <Panel title="Jump to" icon={ExploreOutlinedIcon}>
            <div className="list">{[
              { to: '/sprints', label: 'Sprints', sub: 'Burndown, scope and retros', icon: TimelineOutlinedIcon, color: 'emerald' as const },
              { to: '/work-entries', label: 'Work entries', sub: 'Log time, check in, request leave', icon: WorkHistoryOutlinedIcon, color: 'violet' as const },
              { to: '/repositories', label: 'Repositories', sub: 'Connected GitHub repositories', icon: AccountTreeOutlinedIcon, color: 'sky' as const },
            ].map(link => <Link key={link.to} className="list-row" to={link.to}>
              <span className="row-icon" style={tone(link.color)}><link.icon /></span>
              <span className="grow"><div className="title">{link.label}</div><div className="sub">{link.sub}</div></span>
              <ArrowForwardRoundedIcon fontSize="small" color="action" />
            </Link>)}</div>
          </Panel>
        </Stack>
      </div>
      <Typography variant="caption" color="text.secondary">Business timezone: {project.timezone} · Counts include the project records visible to you.</Typography>
    </Feedback>
  </Stack>;
}

type WorkDetail = WorkItem & {
  retro_sprint_id: string | null; retro_entry_key: string | null;
  assignments: { id: string; user_id: string; display_name: string; active: boolean; valid_from: string; valid_to: string | null }[];
  links: { id: string; related_id: string; related_title: string; kind: string }[];
  comments: { id: string; body: string; author_id: string | null; author_name: string | null; posted_at: string }[];
};

function ItemForm({ item, projectId, onCreated, ticketOnly }: { item?: WorkItem; projectId: string; onCreated?: (item: WorkItem) => void; ticketOnly?: boolean }) {
  const [title, setTitle] = useState(item?.title || '');
  const [description, setDescription] = useState(item?.description || '');
  const [due, setDue] = useState(item?.due_date || '');
  const [state, setState] = useState<WorkStatus>(item?.status || 'open');
  const [kind, setKind] = useState('ticket');
  const [requirements, setRequirements] = useState(item?.requirements || '');
  const [acceptance, setAcceptance] = useState(item?.acceptance_criteria || '');
  const [priority, setPriority] = useState(item?.priority || '');
  const [severity, setSeverity] = useState(item?.severity || '');
  const [category, setCategory] = useState(item?.category_id || '');
  const [estimate, setEstimate] = useState(item?.estimate_minutes?.toString() || '');
  const categories = useRecord<Category[]>('/work-item-categories');
  const change = useChange();

  function submit() {
    const fields = {
      title: title.trim(), description: description || null, due_date: due || null,
      requirements: requirements || null, acceptance_criteria: acceptance || null,
      priority: priority || null, severity: severity || null, category_id: category || null,
      estimate_minutes: estimate ? Number(estimate) : null,
    };
    const changed = item ? Object.fromEntries(Object.entries(fields).filter(([key, value]) =>
      (item[key as keyof WorkItem] ?? null) !== value)) : fields;
    change.mutate(async () => {
      if (item) return write(`/work-items/${item.id}`, 'PATCH', { ...changed, status: state, version: item.version });
      const created = await write<WorkItem>(`/projects/${projectId}/work-items`, 'POST', { ...fields, kind });
      onCreated?.(created);
      return created;
    });
  }

  return <Stack component="form" spacing={2} onSubmit={event => { event.preventDefault(); submit(); }}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <TextField label="Title" required value={title} onChange={event => setTitle(event.target.value)} slotProps={{ htmlInput: { maxLength: 160 } }} />
    <TextField label="Description" multiline minRows={2} value={description} onChange={event => setDescription(event.target.value)} />
    <TextField label="Requirements" multiline value={requirements} onChange={event => setRequirements(event.target.value)} />
    <TextField label="Acceptance criteria" multiline value={acceptance} onChange={event => setAcceptance(event.target.value)} />
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
      {item ? <TextField select label="Status" value={state} onChange={event => setState(event.target.value as WorkStatus)} sx={{ minWidth: 170 }}>
        {[item.status, ...item.allowed_statuses].map(value => <MenuItem value={value} key={value}>{display(value)}</MenuItem>)}
      </TextField> : !ticketOnly && <TextField select label="Type" value={kind} onChange={event => setKind(event.target.value)} sx={{ minWidth: 150 }}>
        <MenuItem value="ticket">Ticket</MenuItem><MenuItem value="action">Action</MenuItem>
      </TextField>}
      <TextField type="date" label="Due date" value={due} onChange={event => setDue(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
    </Stack>
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
      <TextField select label="Priority" value={priority} onChange={event => setPriority(event.target.value)} sx={{ minWidth: 135 }}>
        <MenuItem value="">None</MenuItem>{[...new Set([...priorities, priority].filter(Boolean))].map(value => <MenuItem key={value} value={value}>{display(value)}</MenuItem>)}
      </TextField>
      <TextField select label="Severity" value={severity} onChange={event => setSeverity(event.target.value)} sx={{ minWidth: 135 }}>
        <MenuItem value="">None</MenuItem>{[...new Set([...severities, severity].filter(Boolean))].map(value => <MenuItem key={value} value={value}>{display(value)}</MenuItem>)}
      </TextField>
      <TextField select label="Category" value={category} onChange={event => setCategory(event.target.value)} sx={{ minWidth: 150 }}>
        <MenuItem value="">None</MenuItem>{categories.data?.map(value => <MenuItem key={value.id} value={value.id}>{value.name}</MenuItem>)}
        {category && !categories.data?.some(value => value.id === category) && <MenuItem value={category}>Existing category</MenuItem>}
      </TextField>
      <TextField type="number" label="Estimate in minutes" value={estimate} onChange={event => setEstimate(event.target.value)} slotProps={{ htmlInput: { min: 0, max: 600000 } }} />
      <Button type="submit" variant="contained" disabled={change.isPending || !title.trim()}>{item ? 'Save changes' : 'Create work item'}</Button>
    </Stack>
  </Stack>;
}

function ItemDetails({ item, actor, manages, members, items, mode }: {
  item: WorkDetail; actor: Actor; manages: boolean; members: Membership[]; items: WorkItem[]; mode: WorkItemsMode;
}) {
  const [comment, setComment] = useState('');
  const [person, setPerson] = useState('');
  const [related, setRelated] = useState('');
  const [linkKind, setLinkKind] = useState('depends_on');
  const change = useChange();
  const editable = can(actor, 'work.write') && !item.archived_at;
  const assigned = item.assignments.filter(assignment => assignment.active);
  const canEdit = editable && (manages || actor.userId === item.creator_id || assigned.some(assignment => assignment.user_id === actor.userId));
  const memberName = (id: string) => members.find(member => member.user_id === id)?.display_name || id;
  const prefix = `/work-items/${item.id}`;

  const facts: [string, ReactNode][] = [
    ['Status', <Status value={item.status} />],
    ['Type', display(item.kind)],
    ['Priority', item.priority ? display(item.priority) : '—'],
    ['Severity', item.severity ? display(item.severity) : '—'],
    ['Due date', item.due_date || '—'],
    ['Assignees', assigned.map(assignment => assignment.display_name).join(', ') || 'Unassigned'],
  ];

  return <Stack spacing={2.5}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <div className="sprint-hero">
      <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center"><Status value={item.status} /><span className="pill">{display(item.kind)}</span>
        {item.priority && <span className="pill tone" style={tone(item.priority === 'urgent' || item.priority === 'high' ? 'rose' : 'slate')}>{display(item.priority)} priority</span>}
        {item.due_date && <span className="pill">Due {item.due_date}</span>}</Stack>
      <h2>{item.title}</h2>
      {item.archived_at && <Alert severity="info">Archived {new Date(item.archived_at).toLocaleString()}</Alert>}
      {item.blocked_by_ids.length > 0 && <Alert severity="warning">Waiting on {item.blocked_by_ids.length} {item.blocked_by_ids.length === 1 ? 'dependency' : 'dependencies'}</Alert>}
      {item.retro_sprint_id && <Link to={`/sprints?sprint=${item.retro_sprint_id}${item.retro_entry_key ? `#${item.retro_entry_key}` : ''}`}>Open originating retrospective</Link>}
    </div>
    <div className="two-col">
      <Stack spacing={2.5}>
        <Panel title="Description" icon={NotesRoundedIcon}>
          {item.description ? <Typography className="prose">{item.description}</Typography> : <Typography color="text.secondary">No description yet.</Typography>}
          {item.requirements && <div><div className="field-label">Requirements</div><Typography className="prose">{item.requirements}</Typography></div>}
          {item.acceptance_criteria && <div><div className="field-label">Acceptance criteria</div><Typography className="prose">{item.acceptance_criteria}</Typography></div>}
        </Panel>
        <Panel title="Comments" icon={ChatBubbleOutlineRoundedIcon} badge={item.comments.length}>
          {!item.comments.length && <Typography color="text.secondary">No comments yet.</Typography>}
          {!!item.comments.length && <div className="list">{item.comments.map(entry => {
            const author = entry.author_name || (entry.author_id ? memberName(entry.author_id) : 'GitHub');
            return <div className="list-row align-top" key={entry.id}><Avatar name={author} small />
              <div className="grow"><Stack direction="row" justifyContent="space-between" gap={1}><Typography variant="subtitle2">{author}</Typography><Typography variant="caption" color="text.secondary">{new Date(entry.posted_at).toLocaleString()}</Typography></Stack>
                <Typography className="prose">{entry.body}</Typography></div></div>;
          })}</div>}
          {editable && <Stack component="form" direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems={{ sm: 'flex-start' }} onSubmit={event => {
            event.preventDefault();
            change.mutate(async () => { await write(`${prefix}/comments`, 'POST', { body: comment.trim() }); setComment(''); });
          }}>
            <TextField label="Write a comment" size="small" fullWidth multiline value={comment} onChange={event => setComment(event.target.value)} />
            <Button type="submit" variant="contained" disabled={!comment.trim() || change.isPending}>Post</Button>
          </Stack>}
        </Panel>
        {canEdit && <Panel title="Edit details" subtitle="Change title, status, estimates and other fields." icon={EditOutlinedIcon} collapsible defaultOpen={false}>
          <ItemForm key={item.version} item={item} projectId={item.project_id} />
        </Panel>}
        <ItemFiles prefix={prefix} editable={editable} />
        <ItemHistory prefix={prefix} />
      </Stack>
      <Stack spacing={2.5}>
        <Panel title="Details" icon={InfoOutlinedIcon}>
          <div className="list">{facts.map(([label, value]) => <div key={label} className="list-row" style={{ justifyContent: 'space-between' }}><span className="field-label">{label}</span><span style={{ textAlign: 'right', fontSize: 13 }}>{value}</span></div>)}</div>
          {can(actor,'report.read') && <TicketEffort id={item.id} />}
          {manages && editable && <Button color="warning" variant="outlined" disabled={change.isPending} onClick={() => {
            if (window.confirm('Archive this work item?')) change.mutate(() => write(`${prefix}/archive`, 'POST', { version: item.version }));
          }} sx={{ alignSelf: 'flex-start' }}>Archive work item</Button>}
        </Panel>
        <RemainingEffort key={item.version} item={item} editable={canEdit} />
        <Panel title="People and links" icon={LinkRoundedIcon} badge={item.assignments.length + item.links.length} collapsible>
          {!assigned.length && <Typography color="text.secondary">No active assignees</Typography>}
          <div className="list">
            {item.assignments.map(assignment => <div className="list-row" key={assignment.id}>
              <Avatar name={assignment.display_name} small />
              <div className="grow"><div className="title">{assignment.display_name}</div><div className="sub">{new Date(assignment.valid_from).toLocaleDateString()} → {assignment.valid_to ? new Date(assignment.valid_to).toLocaleDateString() : 'present'}</div></div>
              {assignment.active && manages && editable && <Button size="small" disabled={change.isPending} onClick={() => change.mutate(() => write(`${prefix}/assignments/${assignment.id}`, 'DELETE'))}>End</Button>}
            </div>)}
            {item.links.map(link => <div className="list-row" key={link.id}>
              <span className="row-icon" style={tone(item.blocked_by_ids.includes(link.related_id) ? 'rose' : 'indigo')}><LinkRoundedIcon /></span>
              <div className="grow"><div className="sub">{item.blocked_by_ids.includes(link.related_id) && link.kind === 'depends_on' ? 'Blocked by' : display(link.kind)}</div><Link to={workItemsUrl(mode, link.related_id)}>{link.related_title}</Link></div>
              {manages && editable && <Button size="small" disabled={change.isPending} onClick={() => change.mutate(() => write(`${prefix}/links/${link.id}`, 'DELETE'))}>Remove</Button>}
            </div>)}
          </div>
          {manages && editable && <Stack spacing={1.5}>
            <Stack direction="row" spacing={1}>
              <TextField select size="small" label="Assignee" value={person} onChange={event => setPerson(event.target.value)} fullWidth>
                <MenuItem value="">Select a project member</MenuItem>
                {members.filter(member => !assigned.some(assignment => assignment.user_id === member.user_id)).map(member => <MenuItem key={member.id} value={member.user_id}>{member.display_name}</MenuItem>)}
              </TextField>
              <Button disabled={!person || change.isPending} onClick={() => change.mutate(async () => { await write(`${prefix}/assignments`, 'POST', { user_id: person }); setPerson(''); })}>Assign</Button>
            </Stack>
            <TextField select size="small" label="Relationship" value={linkKind} onChange={event => setLinkKind(event.target.value)}>
              <MenuItem value="depends_on">Depends on</MenuItem><MenuItem value="relates_to">Relates to</MenuItem>
            </TextField>
            <Stack direction="row" spacing={1}>
              <TextField select size="small" label="Related item" value={related} onChange={event => setRelated(event.target.value)} fullWidth>
                <MenuItem value="">Select a work item</MenuItem>{items.filter(row => row.id !== item.id).map(row => <MenuItem key={row.id} value={row.id}>{row.title}</MenuItem>)}
              </TextField>
              <Button disabled={!related || change.isPending} onClick={() => change.mutate(async () => { await write(`${prefix}/links`, 'POST', { related_id: related, kind: linkKind }); setRelated(''); })}>Link</Button>
            </Stack>
          </Stack>}
        </Panel>
        {canEdit && item.kind === 'ticket' && <Suspense fallback={<Feedback loading />}><OutboundIssue item={item} /></Suspense>}
      </Stack>
    </div>
  </Stack>;
}

function TicketEffort({ id }: { id: string }) {
  const effort = useRecord<{ approved_minutes: number; members: { user_id: string; display_name: string; minutes: number }[] }>(`/work-items/${id}/effort`);
  return <Feedback error={effort.error} loading={effort.isPending}>{effort.data && <Stack>
    <Typography variant="body2"><strong>Approved worklogs:</strong> {effort.data.approved_minutes} min</Typography>
    {effort.data.members.map(member => <Typography variant="caption" color="text.secondary" key={member.user_id}>{member.display_name} · {member.minutes} min</Typography>)}
  </Stack>}</Feedback>;
}

function RemainingEffort({ item, editable }: { item: WorkItem; editable: boolean }) {
  const [remaining, setRemaining] = useState(item.remaining_minutes?.toString() || '');
  const change = useChange();
  return <Panel title="Effort" subtitle="All values in minutes" icon={TimerOutlinedIcon}>
    <div className="kpis">{[['Baseline', item.baseline_estimate_minutes], ['Estimate', item.estimate_minutes], ['Remaining', item.remaining_minutes]].map(([label, value]) =>
      <div className="kpi" key={label as string}><div className="k">{label}</div><div className="v num">{value ?? '—'}</div></div>)}</div>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {editable && <Stack component="form" direction="row" spacing={1} onSubmit={event => {
      event.preventDefault();
      change.mutate(() => write(`/work-items/${item.id}/remaining`, 'PUT', { version: item.version, remaining_minutes: Number(remaining) }));
    }}>
      <TextField required size="small" type="number" label="Remaining minutes" value={remaining} onChange={event => setRemaining(event.target.value)} slotProps={{ htmlInput: { min: 0, max: 600000 } }} />
      <Button type="submit" disabled={!remaining || change.isPending}>Update</Button>
    </Stack>}
  </Panel>;
}

function ItemFiles({ prefix, editable }: { prefix: string; editable: boolean }) {
  const path = `${prefix}/attachments`;
  const files = useList<Attachment>(path);
  const change = useChange();
  return <Panel title="Attachments" icon={AttachFileRoundedIcon} badge={files.data?.length} collapsible defaultOpen={false}>
    <Feedback error={files.error} loading={files.isPending}>
      {!files.data?.length && <Typography color="text.secondary">No files attached.</Typography>}
      {files.data?.map(file => <Button key={file.id} startIcon={<FileDownloadOutlinedIcon />} onClick={() => change.mutate(() => download(`${path}/${file.id}/download`, file.filename))} sx={{ alignSelf: 'flex-start' }}>Download {file.filename}</Button>)}
    </Feedback>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {editable && <Button component="label" disabled={change.isPending} sx={{ alignSelf: 'flex-start' }}>Attach file
      <input type="file" hidden onChange={event => {
        const file = event.target.files?.[0];
        event.target.value = '';
        if (file) change.mutate(() => api(`${path}?filename=${encodeURIComponent(file.name)}`, {
          method: 'POST', body: file, headers: { 'Content-Type': file.type || 'application/octet-stream' },
        }));
      }} />
    </Button>}
  </Panel>;
}

function ItemHistory({ prefix }: { prefix: string }) {
  const history = useList<HistoryEntry>(`${prefix}/history`);
  return <Panel title="Change history" icon={HistoryRoundedIcon} badge={history.data?.length} collapsible defaultOpen={false}>
    <Feedback error={history.error} loading={history.isPending}>
      {history.data?.map(entry => <details key={entry.id}>
        <summary>{display(entry.event_type)} · {entry.actor_name || display(entry.source)} · {new Date(entry.occurred_at).toLocaleString()}</summary>
        {Object.entries(entry.after_data).filter(([field, value]) =>
          !['id', 'version', 'updated_at', 'created_at', 'details'].includes(field) &&
          JSON.stringify(entry.before_data[field]) !== JSON.stringify(value)).map(([field, value]) =>
          <Typography variant="body2" key={field}><strong>{display(field)}:</strong> {String(entry.before_data[field] ?? '—')} → {String(value ?? '—')}</Typography>)}
      </details>)}
    </Feedback>
  </Panel>;
}

function TicketBoard({ items, actor, manages, itemMeta, refresh, itemUrl }: {
  items: WorkItem[]; actor: Actor; manages: boolean;
  itemMeta: (item: WorkItem) => ReactNode; refresh: () => Promise<unknown>; itemUrl: (id: string) => string;
}) {
  const change = useChange();
  const [draggedId, setDraggedId] = useState<string | null>(null);
  const [message, setMessage] = useState('');
  const board = useRef<HTMLDivElement>(null);
  const touch = useRef<{ pointerId: number; startX: number; startY: number; x: number; frame: number | null } | null>(null);
  const draggedItem = items.find(item => item.id === draggedId);
  const ticketType = 'application/x-acuityflow-ticket';

  useEffect(() => () => {
    const frame = touch.current?.frame;
    if (frame != null) cancelAnimationFrame(frame);
  }, []);

  function canMove(item: WorkItem) {
    return !item.archived_at && item.allowed_statuses.length > 0 && can(actor, 'work.write') &&
      (manages || item.creator_id === actor.userId || item.assignee_ids.includes(actor.userId));
  }

  function canDrop(item: WorkItem, status: WorkStatus) {
    return !change.isPending && canMove(item) && item.status !== status && item.allowed_statuses.includes(status);
  }

  function move(item: WorkItem, status: WorkStatus) {
    if (!canDrop(item, status)) return;
    setMessage(`Moving ${item.title} to ${display(status)}…`);
    change.mutate(async () => {
      try {
        await write(`/work-items/${item.id}`, 'PATCH', { version: item.version, status });
      } catch (error) {
        if (error instanceof ApiError && error.status === 409) await refresh();
        throw error;
      }
    }, {
      onSuccess: () => setMessage(`${item.title} moved to ${display(status)}.`),
      onError: () => setMessage(''),
    });
  }

  function startTouchDrag(event: PointerEvent<HTMLElement>) {
    if (event.pointerType === 'mouse' || !event.isPrimary || change.isPending || touch.current) return;
    const { pointerId, clientX, clientY } = event;
    event.currentTarget.setPointerCapture(pointerId);
    touch.current = { pointerId, startX: clientX, startY: clientY, x: clientX, frame: null };
  }

  function trackTouchDrag(event: PointerEvent<HTMLElement>, item: WorkItem) {
    const gesture = touch.current;
    if (!gesture || gesture.pointerId !== event.pointerId) return;
    gesture.x = event.clientX;
    if (gesture.frame !== null || Math.hypot(event.clientX - gesture.startX, event.clientY - gesture.startY) < 8) return;
    setDraggedId(item.id);

    const scrollBoard = () => {
      const grid = board.current;
      if (!grid || touch.current !== gesture) return;
      const { left, right } = grid.getBoundingClientRect();
      if (gesture.x < left + 40) grid.scrollLeft -= 10;
      else if (gesture.x > right - 40) grid.scrollLeft += 10;
      gesture.frame = requestAnimationFrame(scrollBoard);
    };

    gesture.frame = requestAnimationFrame(scrollBoard);
  }

  function endTouchDrag(event: PointerEvent<HTMLElement>, item: WorkItem) {
    const gesture = touch.current;
    if (!gesture || gesture.pointerId !== event.pointerId) return;
    touch.current = null;
    if (gesture.frame === null) return;
    cancelAnimationFrame(gesture.frame);
    setDraggedId(null);
    if (event.type !== 'pointerup') return;
    const column = document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLElement>('[data-board-status]');
    if (column && board.current?.contains(column)) move(item, column.dataset.boardStatus as WorkStatus);
  }

  return <Stack spacing={1}>
    <Typography variant="body2" color="text.secondary" className="board-feedback" role="status">
      {message || (items.some(canMove) ? 'Tip: drag a ticket to another column to change its status.' : '')}
    </Typography>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <div ref={board} className="board-grid" role="region" aria-label="Ticket status columns" tabIndex={0}>
      {states.map(status => {
        const columnItems = items.filter(item => item.status === status);
        const acceptsDrop = !!draggedItem && canDrop(draggedItem, status);
        return <section key={status} aria-labelledby={`board-${status}`} data-board-status={status}
          className={`board-column${acceptsDrop ? ' board-column-drop-target' : ''}`}
          onDragOver={event => {
            if (!acceptsDrop || !event.dataTransfer.types.includes(ticketType)) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = 'move';
          }}
          onDrop={event => {
            if (!acceptsDrop || !draggedItem || event.dataTransfer.getData(ticketType) !== draggedItem.id) return;
            event.preventDefault();
            setDraggedId(null);
            move(draggedItem, status);
          }}>
          <h2 id={`board-${status}`} className="board-column-header">{display(status)}<span>{columnItems.length}</span></h2>
          {!columnItems.length && <p className="board-column-empty">No tickets</p>}
          {columnItems.map(item => {
            const movable = canMove(item);
            return <article className={`board-ticket${draggedId === item.id ? ' board-ticket-dragging' : ''}`} style={tone(priorityTone(item.priority))} key={item.id} draggable={movable && !change.isPending}
              onDragStart={event => {
                if (event.target !== event.currentTarget || !movable || change.isPending || touch.current) {
                  event.preventDefault();
                  return;
                }
                event.dataTransfer.setData(ticketType, item.id);
                event.dataTransfer.effectAllowed = 'move';
                setDraggedId(item.id);
              }}
              onDragEnd={() => setDraggedId(null)}>
              <div className="board-ticket-heading">
                <Link className="board-ticket-title" to={itemUrl(item.id)} draggable={false}>{item.title}</Link>
                {movable && <span className="board-ticket-grip" aria-hidden="true"
                  onPointerDown={startTouchDrag}
                  onPointerMove={event => trackTouchDrag(event, item)}
                  onPointerUp={event => endTouchDrag(event, item)}
                  onPointerCancel={event => endTouchDrag(event, item)}
                  onLostPointerCapture={event => endTouchDrag(event, item)}>
                  <DragIndicatorIcon fontSize="small" />
                </span>}
              </div>
              <div className="board-ticket-meta">{itemMeta(item)}</div>
            </article>;
          })}
        </section>;
      })}
    </div>
  </Stack>;
}

export function WorkItems({ actor, project, manages, members, mode, itemId }: {
  actor: Actor; project: Project; manages: boolean; members: Membership[]; mode: WorkItemsMode; itemId?: string;
}) {
  const [archived, setArchived] = useState(false);
  const records = useList<WorkItem>(`/projects/${project.id}/work-items?archived=${archived}`);
  const categories = useRecord<Category[]>('/work-item-categories');
  const selected = useRecord<WorkDetail>(`/work-items/${itemId}`, !!itemId);
  const navigate = useNavigate();
  const location = useLocation();
  const routeParams = new URLSearchParams(location.search);
  useEffect(() => {
    if (routeParams.get('create') === '1' && can(actor, 'work.write')) setCreating(mode);
  }, [location.search, mode, actor]);
  const routeFor = (id?: string) => {
    const params = new URLSearchParams(location.search);
    if (id) params.delete('create');
    if (mode === 'board') params.set('view', 'board'); else params.delete('view');
    const path = id ? `/work-items/${id}` : '/work-items';
    return params.size ? `${path}?${params}` : path;
  };
  const statusFilter = states.includes(routeParams.get('status') as WorkStatus) ? routeParams.get('status') || '' : '';
  const blockedOnly = routeParams.get('blocked') === '1';
  const overdueOnly = routeParams.get('overdue') === '1';
  const today = businessDate(project.timezone);
  const setRouteFilter = (key: string, value: string) => {
    const params = new URLSearchParams(location.search);
    if (value) params.set(key, value); else params.delete(key);
    navigate({ pathname: location.pathname, search: params.toString() ? `?${params}` : '' }, { replace: true });
  };
  const [search, setSearch] = useState('');
  const [creating, setCreating] = useState<WorkItemsMode | null>(null);
  const [assignee, setAssignee] = useState('');
  const [priority, setPriority] = useState('');
  const [severity, setSeverity] = useState('');
  const [category, setCategory] = useState('');
  const [sort, setSort] = useState('recent');
  const [showFilters, setShowFilters] = useState(false);
  const activeFilters = [assignee, priority, severity, category, statusFilter, blockedOnly ? 'blocked' : '', overdueOnly ? 'overdue' : ''].filter(Boolean).length;
  const items = records.data || [];
  const shown = items.filter(item =>
    (mode !== 'board' || item.kind === 'ticket') &&
    item.title.toLocaleLowerCase().includes(search.toLocaleLowerCase()) &&
    (!assignee || (assignee === 'unassigned' ? !item.assignee_ids.length : item.assignee_ids.includes(assignee))) &&
    (!statusFilter || item.status === statusFilter) && (!blockedOnly || (item.status !== 'done' && item.status !== 'cancelled' && (item.status === 'blocked' || item.blocked_by_ids.length > 0))) &&
    (!overdueOnly || (!!item.due_date && item.due_date < today && !['done', 'cancelled'].includes(item.status))) &&
    (!priority || item.priority === priority) && (!severity || item.severity === severity) &&
    (!category || item.category_id === category));
  if (sort === 'priority') shown.sort((a, b) => priorities.indexOf(b.priority || '') - priorities.indexOf(a.priority || ''));
  if (sort === 'severity') shown.sort((a, b) => severities.indexOf(b.severity || '') - severities.indexOf(a.severity || ''));
  if (sort === 'title') shown.sort((a, b) => a.title.localeCompare(b.title));
  if (sort === 'status') shown.sort((a, b) => states.indexOf(a.status) - states.indexOf(b.status));
  if (sort === 'due') shown.sort((a, b) => (a.due_date || '9999-12-31').localeCompare(b.due_date || '9999-12-31'));
  const itemMeta = (item: WorkItem) => {
    const names = item.assignee_ids.map(id => members.find(member => member.user_id === id)?.display_name || id);
    return <>
      <span className="pill"><PersonOutlineRoundedIcon />{names.length ? names.join(', ') : 'Unassigned'}</span>
      {item.priority && <span className="pill tone" style={tone(priorityTone(item.priority))}>{display(item.priority)}</span>}
      {item.severity && <span className="pill">{display(item.severity)}</span>}
      {item.due_date && <span className="pill"><EventOutlinedIcon />{item.due_date}</span>}
      {item.blocked_by_ids.length > 0 && <span className="pill tone" style={tone('rose')}>Blocked by {item.blocked_by_ids.length}</span>}
    </>;
  };
  return <Stack spacing={2.5}>
    <div className="toolbar">
      <TextField size="small" placeholder="Search work items" value={search} onChange={event => setSearch(event.target.value)} sx={{ minWidth: 240, flex: '1 1 240px', maxWidth: 380 }}
        slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchRoundedIcon fontSize="small" /></InputAdornment> }, htmlInput: { 'aria-label': 'Search work items' } }} />
      <Button variant={showFilters || activeFilters ? 'outlined' : 'text'} startIcon={<TuneRoundedIcon />} onClick={() => setShowFilters(open => !open)} aria-expanded={showFilters}>
        Filters{activeFilters ? ` (${activeFilters})` : ''}
      </Button>
      <TextField select size="small" label="Sort by" value={sort} onChange={event => setSort(event.target.value)} sx={{ minWidth: 150 }}>
        <MenuItem value="recent">Newest first</MenuItem><MenuItem value="title">Title</MenuItem><MenuItem value="status">Status</MenuItem><MenuItem value="due">Due date</MenuItem><MenuItem value="priority">Priority</MenuItem><MenuItem value="severity">Severity</MenuItem>
      </TextField>
      <Button color="inherit" sx={{ color: 'text.secondary' }} startIcon={<Inventory2OutlinedIcon />} onClick={() => setArchived(value => !value)}>{archived ? 'Showing archived' : 'Show archived'}</Button>
      <span className="spacer" />
      <Typography variant="body2" color="text.secondary" className="num">{records.error ? 'Results unavailable' : records.isPending ? 'Loading results' : `${shown.length} shown`}</Typography>
      {can(actor, 'work.write') && <Button variant="contained" startIcon={creating ? undefined : <AddRoundedIcon />} onClick={() => { setArchived(false); if (creating) { setCreating(null); if (routeParams.get('create') === '1') setRouteFilter('create', ''); } else setCreating(mode); }}>{creating ? 'Cancel' : mode === 'board' ? 'New ticket' : 'New work item'}</Button>}
    </div>
    <Collapse in={showFilters} unmountOnExit={false}>
      <Stack direction="row" gap={1.5} flexWrap="wrap" alignItems="center">
        <TextField select size="small" label="Status" value={statusFilter} onChange={event => setRouteFilter('status', event.target.value)} sx={{ minWidth: 150 }}>
          <MenuItem value="">All statuses</MenuItem>{states.map(value => <MenuItem key={value} value={value}>{display(value)}</MenuItem>)}
        </TextField>
        <Button variant={overdueOnly ? 'contained' : 'outlined'} onClick={() => setRouteFilter('overdue', overdueOnly ? '' : '1')} aria-pressed={overdueOnly}>Overdue only</Button>
        <Button variant={blockedOnly ? 'contained' : 'outlined'} onClick={() => setRouteFilter('blocked', blockedOnly ? '' : '1')} aria-pressed={blockedOnly}>Blocked only</Button>
        <TextField select size="small" label="Assignee" value={assignee} onChange={event => setAssignee(event.target.value)} sx={{ minWidth: 170 }}>
          <MenuItem value="">All assignees</MenuItem><MenuItem value="unassigned">Unassigned</MenuItem>
          {members.map(member => <MenuItem key={member.id} value={member.user_id}>{member.display_name}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Priority" value={priority} onChange={event => setPriority(event.target.value)} sx={{ minWidth: 140 }}>
          <MenuItem value="">All priorities</MenuItem>{priorities.map(value => <MenuItem key={value} value={value}>{display(value)}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Severity" value={severity} onChange={event => setSeverity(event.target.value)} sx={{ minWidth: 140 }}>
          <MenuItem value="">All severities</MenuItem>{severities.map(value => <MenuItem key={value} value={value}>{display(value)}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Category" value={category} onChange={event => setCategory(event.target.value)} sx={{ minWidth: 150 }}>
          <MenuItem value="">All categories</MenuItem>{categories.data?.map(value => <MenuItem key={value.id} value={value.id}>{value.name}</MenuItem>)}
        </TextField>
        {activeFilters > 0 && <Button size="small" onClick={() => { setAssignee(''); setPriority(''); setSeverity(''); setCategory(''); navigate(workItemsUrl(mode), { replace: true }); }}>Clear filters</Button>}
      </Stack>
    </Collapse>
    {creating && <Panel title={creating === 'board' ? 'New ticket' : 'New work item'} subtitle="Only the title is required — you can fill in the rest later." icon={AddRoundedIcon}><ItemForm ticketOnly={creating === 'board'} projectId={project.id} onCreated={item => { setCreating(null); navigate(routeFor(item.id)); }} /></Panel>}
    <Feedback error={records.error} loading={records.isPending} variant="work" onRetry={() => { void records.refetch(); }}>
      {!shown.length && <EmptyState icon={SearchRoundedIcon} title={search || activeFilters ? 'No work items match your filters' : 'No work items yet'}>{search || activeFilters ? 'Try a different search or clear the filters.' : 'Create the first one with the New button.'}</EmptyState>}
      {mode === 'board' ? <TicketBoard key={String(archived)} items={shown} actor={actor} manages={manages} itemMeta={itemMeta} refresh={records.refetch} itemUrl={id => routeFor(id)} /> : !!shown.length && <div className="table-scroll" role="region" aria-label="Work items table" tabIndex={0}>
        <table className="workspace-table work-items-table">
          <thead><tr>
            <th scope="col" aria-sort={sort === 'title' ? 'ascending' : undefined}><button className="table-sort" onClick={() => setSort('title')}>Work item{sort === 'title' ? ' ↑' : ''}</button></th>
            <th scope="col" aria-sort={sort === 'status' ? 'ascending' : undefined}><button className="table-sort" onClick={() => setSort('status')}>Status{sort === 'status' ? ' ↑' : ''}</button></th>
            <th scope="col" aria-sort={sort === 'priority' ? 'descending' : undefined}><button className="table-sort" onClick={() => setSort('priority')}>Priority{sort === 'priority' ? ' ↓' : ''}</button></th>
            <th scope="col">Owner</th>
            <th scope="col" aria-sort={sort === 'due' ? 'ascending' : undefined}><button className="table-sort" onClick={() => setSort('due')}>Due{sort === 'due' ? ' ↑' : ''}</button></th>
          </tr></thead>
          <tbody>{shown.map(item => <tr key={item.id}>
            <td><Link to={routeFor(item.id)}>{item.title}</Link><span className="table-item-kind">{display(item.kind)}</span></td>
            <td><Status value={item.status} /></td>
            <td>{item.priority ? display(item.priority) : '—'}</td>
            <td>{item.assignee_ids.length ? item.assignee_ids.map(id => members.find(member => member.user_id === id)?.display_name || 'Unknown member').join(', ') : 'Unassigned'}</td>
            <td>{item.due_date || '—'}</td>
          </tr>)}</tbody>
        </table>
      </div>}
    </Feedback>
    <Drawer anchor="right" open={!!itemId} onClose={() => navigate(routeFor())} slotProps={{ paper: { className: 'work-inspector', 'aria-label': 'Work item details' } }}>
      <div className="inspector-top"><strong>Work item details</strong><Button component={Link} to={routeFor()} startIcon={<CloseRoundedIcon />} size="small">Close</Button></div>
      <div className="inspector-body"><Feedback error={selected.error} loading={selected.isPending} variant="work" onRetry={() => { void selected.refetch(); }}>
        {selected.data && <ItemDetails key={selected.data.id} item={selected.data} actor={actor} manages={manages} members={members} items={items} mode={mode} />}
      </Feedback></div>
    </Drawer>
  </Stack>;
}
