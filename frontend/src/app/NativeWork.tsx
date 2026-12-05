import { Alert, Button, MenuItem, Stack, TextField, Typography } from '@mui/material';
import DragIndicatorIcon from '@mui/icons-material/DragIndicator';
import { lazy, Suspense, useEffect, useRef, useState, type PointerEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ApiError, api, download, write } from '../api/client';
import { type Actor, type Membership, type Project, type Sprint, type WorkItem, type WorkStatus, businessDate, can, display, Feedback, Panel, Status, useChange, useList, useRecord } from './native';

const OutboundIssue = lazy(() => import('./NativeGitHub').then(module => ({ default: module.OutboundIssue })));

const priorities = ['low', 'normal', 'high', 'urgent'];
const severities = ['minor', 'moderate', 'major', 'critical'];
type Category = { id: string; name: string };
type Attachment = { id: string; filename: string };
type HistoryEntry = { id: string; event_type: string; actor_name: string | null; occurred_at: string; source: string; before_data: Record<string, unknown>; after_data: Record<string, unknown> };

const states: WorkStatus[] = ['open', 'in_progress', 'blocked', 'done', 'cancelled'];

export type WorkItemsMode = 'board' | 'list';

export function workItemsUrl(mode: WorkItemsMode, itemId?: string) {
  const path = itemId ? `/work-items/${itemId}` : '/work-items';
  return mode === 'list' ? `${path}?view=list` : path;
}

export function Overview({ project, actor }: { project: Project; actor: Actor }) {
  const work = useList<WorkItem>(`/projects/${project.id}/work-items`);
  const sprints = useList<Sprint>(`/projects/${project.id}/sprints`);
  const active = sprints.data?.find(sprint => sprint.state === 'active');
  const blocked = work.data?.filter(item => (item.status === 'blocked' || item.blocked_by_ids.length > 0) && !['done', 'cancelled'].includes(item.status)) || [];
  const overdue = work.data?.filter(item => item.due_date && item.due_date < businessDate(project.timezone) && !['done', 'cancelled'].includes(item.status)) || [];
  return <Stack spacing={2}>
    <Typography variant="body2" color="text.secondary">{project.name} · Business timezone: {project.timezone} · Counts from visible project records</Typography>
    <Feedback error={work.error || sprints.error} loading={work.isPending || sprints.isPending}>
      <div className="metric-grid">{[
        ['Work items', work.data?.length],
        ['In progress', work.data?.filter(item => item.status === 'in_progress').length],
        ['Blocked', blocked.length],
        ['Overdue', overdue.length],
        ['Unassigned', work.data?.filter(item => !item.assignee_ids.length).length],
      ].map(([label, count]) => <div className="metric-card" key={label}><div className="metric-label">{label}</div><div className="metric-value">{count}</div></div>)}</div>
      <Panel title="Needs attention">
        {blocked.length ? blocked.slice(0, 5).map(item => <div className="data-row" key={item.id}><Button component={Link} to={`/work-items/${item.id}`}>{item.title}</Button><Status value="blocked" /></div>)
          : <Typography color="text.secondary">No blocked items in this project.</Typography>}
        {overdue.length > 0 && <Typography variant="body2" color="warning.main">{overdue.length} unfinished {overdue.length === 1 ? 'item is' : 'items are'} past due.</Typography>}
      </Panel>
      <Panel title="Active sprint">
        {active ? <Stack><Typography>{active.name}</Typography><Typography color="text.secondary">{active.start_date} to {active.end_date}</Typography><Button component={Link} to="/sprints" sx={{ alignSelf: 'flex-start' }}>View sprints</Button></Stack>
          : <Typography color="text.secondary">No sprint is active.</Typography>}
      </Panel>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
        <Button component={Link} to="/my-work" variant="outlined">Open My Work</Button>
        {can(actor, 'work.approve') && <Button component={Link} to="/actions" variant="outlined">Open Action Center</Button>}
      </Stack>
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

  return <Stack spacing={2}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Panel title={item.title}>
      <Stack direction="row" spacing={1} alignItems="center"><Status value={item.status} /><Typography>{display(item.kind)}</Typography></Stack>
      {item.archived_at && <Alert severity="info">Archived {new Date(item.archived_at).toLocaleString()}</Alert>}
      {item.blocked_by_ids.length > 0 && <Alert severity="warning">Waiting on {item.blocked_by_ids.length} dependencies</Alert>}
      {item.retro_sprint_id && <Link to={`/sprints?sprint=${item.retro_sprint_id}${item.retro_entry_key ? `#${item.retro_entry_key}` : ''}`}>Open originating retrospective</Link>}
      {can(actor,'report.read') && <TicketEffort id={item.id} />}
      {item.description && <Typography sx={{ whiteSpace: 'pre-wrap' }}>{item.description}</Typography>}
      {item.requirements && <Typography sx={{ whiteSpace: 'pre-wrap' }}>Requirements: {item.requirements}</Typography>}
      {item.acceptance_criteria && <Typography sx={{ whiteSpace: 'pre-wrap' }}>Acceptance criteria: {item.acceptance_criteria}</Typography>}
      {item.priority && <Typography>Priority: {display(item.priority)}</Typography>}
      {item.severity && <Typography>Severity: {display(item.severity)}</Typography>}
      {item.due_date && <Typography variant="body2">Due {item.due_date}</Typography>}
      {manages && editable && <Button color="warning" disabled={change.isPending} onClick={() => {
        if (window.confirm('Archive this work item?')) change.mutate(() => write(`${prefix}/archive`, 'POST', { version: item.version }));
      }}>Archive work item</Button>}
      {canEdit && <ItemForm key={item.version} item={item} projectId={item.project_id} />}
    </Panel>
    <RemainingEffort key={item.version} item={item} editable={canEdit} />
    {canEdit && item.kind === 'ticket' && <Suspense fallback={<Feedback loading />}><OutboundIssue item={item} /></Suspense>}
    <Panel title="Assignments and links">
      {!assigned.length && <Typography>No active assignees</Typography>}
      {item.assignments.map(assignment => <div className="data-row" key={assignment.id}>
        <Typography>{assignment.display_name} ? {new Date(assignment.valid_from).toLocaleString()} to {assignment.valid_to ? new Date(assignment.valid_to).toLocaleString() : 'present'}</Typography>
        {assignment.active && manages && editable && <Button disabled={change.isPending} onClick={() => change.mutate(() => write(`${prefix}/assignments/${assignment.id}`, 'DELETE'))}>End assignment</Button>}
      </div>)}
      {item.links.map(link => <div className="data-row" key={link.id}>
        <Typography>{item.blocked_by_ids.includes(link.related_id) && link.kind === 'depends_on' ? 'Blocked by' : display(link.kind)} ? <Link to={workItemsUrl(mode, link.related_id)}>{link.related_title}</Link></Typography>
        {manages && editable && <Button disabled={change.isPending} onClick={() => change.mutate(() => write(`${prefix}/links/${link.id}`, 'DELETE'))}>Remove link</Button>}
      </div>)}
      {manages && editable && <Stack spacing={2}>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
          <TextField select size="small" label="Assignee" value={person} onChange={event => setPerson(event.target.value)} sx={{ minWidth: 200 }}>
            <MenuItem value="">Select a project member</MenuItem>
            {members.filter(member => !assigned.some(assignment => assignment.user_id === member.user_id)).map(member => <MenuItem key={member.id} value={member.user_id}>{member.display_name}</MenuItem>)}
          </TextField>
          <Button disabled={!person || change.isPending} onClick={() => change.mutate(async () => { await write(`${prefix}/assignments`, 'POST', { user_id: person }); setPerson(''); })}>Assign</Button>
        </Stack>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
          <TextField select size="small" label="Relationship" value={linkKind} onChange={event => setLinkKind(event.target.value)} sx={{ minWidth: 145 }}>
            <MenuItem value="depends_on">Depends on</MenuItem><MenuItem value="relates_to">Relates to</MenuItem>
          </TextField>
          <TextField select size="small" label="Related item" value={related} onChange={event => setRelated(event.target.value)} sx={{ minWidth: 200 }}>
            <MenuItem value="">Select a work item</MenuItem>{items.filter(row => row.id !== item.id).map(row => <MenuItem key={row.id} value={row.id}>{row.title}</MenuItem>)}
          </TextField>
          <Button disabled={!related || change.isPending} onClick={() => change.mutate(async () => { await write(`${prefix}/links`, 'POST', { related_id: related, kind: linkKind }); setRelated(''); })}>Link work item</Button>
        </Stack>
      </Stack>}
    </Panel>
    <Panel title="Comments">
      {!item.comments.length && <Typography color="text.secondary">No comments yet.</Typography>}
      {item.comments.map(entry => <div className="data-row" key={entry.id}><div><Typography variant="subtitle2">{entry.author_name || (entry.author_id ? memberName(entry.author_id) : 'GitHub')}</Typography><Typography sx={{ whiteSpace: 'pre-wrap' }}>{entry.body}</Typography></div><Typography variant="body2" color="text.secondary">{new Date(entry.posted_at).toLocaleString()}</Typography></div>)}
      {editable && <Stack component="form" direction={{ xs: 'column', sm: 'row' }} spacing={1} onSubmit={event => {
        event.preventDefault();
        change.mutate(async () => { await write(`${prefix}/comments`, 'POST', { body: comment.trim() }); setComment(''); });
      }}>
        <TextField label="Comment" size="small" fullWidth multiline value={comment} onChange={event => setComment(event.target.value)} />
        <Button type="submit" variant="contained" disabled={!comment.trim() || change.isPending}>Post comment</Button>
      </Stack>}
    </Panel>
    <ItemFiles prefix={prefix} editable={editable} />
    <ItemHistory prefix={prefix} />
  </Stack>;
}

function TicketEffort({ id }: { id: string }) {
  const effort = useRecord<{ approved_minutes: number; members: { user_id: string; display_name: string; minutes: number }[] }>(`/work-items/${id}/effort`);
  return <Feedback error={effort.error} loading={effort.isPending}>{effort.data && <Stack>
    <Typography variant="body2">Approved worklogs ? {effort.data.approved_minutes} min</Typography>
    {effort.data.members.map(member => <Typography variant="caption" key={member.user_id}>{member.display_name} ? {member.minutes} min</Typography>)}
  </Stack>}</Feedback>;
}

function RemainingEffort({ item, editable }: { item: WorkItem; editable: boolean }) {
  const [remaining, setRemaining] = useState(item.remaining_minutes?.toString() || '');
  const change = useChange();
  return <Panel title="Effort">
    <Typography>Baseline: {item.baseline_estimate_minutes ?? '?'} ? Estimate: {item.estimate_minutes ?? '?'} ? Remaining: {item.remaining_minutes ?? '?'} minutes</Typography>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {editable && <Stack component="form" direction="row" spacing={1} onSubmit={event => {
      event.preventDefault();
      change.mutate(() => write(`/work-items/${item.id}/remaining`, 'PUT', { version: item.version, remaining_minutes: Number(remaining) }));
    }}>
      <TextField required type="number" label="Remaining minutes" value={remaining} onChange={event => setRemaining(event.target.value)} slotProps={{ htmlInput: { min: 0, max: 600000 } }} />
      <Button type="submit" disabled={!remaining || change.isPending}>Update remaining effort</Button>
    </Stack>}
  </Panel>;
}

function ItemFiles({ prefix, editable }: { prefix: string; editable: boolean }) {
  const path = `${prefix}/attachments`;
  const files = useList<Attachment>(path);
  const change = useChange();
  return <Panel title="Attachments">
    <Feedback error={files.error} loading={files.isPending}>
      {files.data?.map(file => <Button key={file.id} onClick={() => change.mutate(() => download(`${path}/${file.id}/download`, file.filename))} sx={{ alignSelf: 'flex-start' }}>Download {file.filename}</Button>)}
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
  return <Panel title="Change history">
    <Feedback error={history.error} loading={history.isPending}>
      {history.data?.map(entry => <details key={entry.id}>
        <summary>{display(entry.event_type)} ? {entry.actor_name || display(entry.source)} ? {new Date(entry.occurred_at).toLocaleString()}</summary>
        {Object.entries(entry.after_data).filter(([field, value]) =>
          !['id', 'version', 'updated_at', 'created_at', 'details'].includes(field) &&
          JSON.stringify(entry.before_data[field]) !== JSON.stringify(value)).map(([field, value]) =>
          <Typography variant="body2" key={field}>{display(field)}: {String(entry.before_data[field] ?? '?')} ? {String(value ?? '?')}</Typography>)}
      </details>)}
    </Feedback>
  </Panel>;
}

function TicketBoard({ items, actor, manages, itemMeta, refresh }: {
  items: WorkItem[]; actor: Actor; manages: boolean;
  itemMeta: (item: WorkItem) => string; refresh: () => Promise<unknown>;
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
      {message || (items.some(canMove) ? 'Drag a ticket to another status column.' : '')}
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
            return <article className={`board-ticket${draggedId === item.id ? ' board-ticket-dragging' : ''}`} key={item.id} draggable={movable && !change.isPending}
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
                <Link className="board-ticket-title" to={workItemsUrl('board', item.id)} draggable={false}>{item.title}</Link>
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
  const [search, setSearch] = useState('');
  const [creating, setCreating] = useState<WorkItemsMode | null>(null);
  const [assignee, setAssignee] = useState('');
  const [priority, setPriority] = useState('');
  const [severity, setSeverity] = useState('');
  const [category, setCategory] = useState('');
  const [sort, setSort] = useState('recent');
  const items = records.data || [];
  const shown = items.filter(item =>
    (mode !== 'board' || item.kind === 'ticket') &&
    item.title.toLocaleLowerCase().includes(search.toLocaleLowerCase()) &&
    (!assignee || (assignee === 'unassigned' ? !item.assignee_ids.length : item.assignee_ids.includes(assignee))) &&
    (!priority || item.priority === priority) && (!severity || item.severity === severity) &&
    (!category || item.category_id === category));
  if (sort === 'priority') shown.sort((a, b) => priorities.indexOf(b.priority || '') - priorities.indexOf(a.priority || ''));
  if (sort === 'severity') shown.sort((a, b) => severities.indexOf(b.severity || '') - severities.indexOf(a.severity || ''));
  const itemMeta = (item: WorkItem) => [
    item.assignee_ids.map(id => members.find(member => member.user_id === id)?.display_name || id).join(', ') || 'Unassigned',
    item.priority && `Priority: ${display(item.priority)}`,
    item.severity && `Severity: ${display(item.severity)}`,
    item.blocked_by_ids.length > 0 && `Blocked by ${item.blocked_by_ids.length}`,
  ].filter(Boolean).join(' · ');
  if (itemId) return <Stack spacing={2}>
    <Button component={Link} to={workItemsUrl(mode)} sx={{ alignSelf: 'flex-start' }}>Back to {mode === 'board' ? 'Kanban' : 'list'}</Button>
    <Feedback error={selected.error} loading={selected.isPending}>
      {selected.data && <ItemDetails key={selected.data.id} item={selected.data} actor={actor} manages={manages} members={members} items={items} mode={mode} />}
    </Feedback>
  </Stack>;

  return <Stack spacing={2}>
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
      <TextField size="small" label="Search work items" value={search} onChange={event => setSearch(event.target.value)} />
      {can(actor, 'work.write') && <Button variant="contained" onClick={() => { setArchived(false); setCreating(open => open ? null : mode); }}>{creating ? 'Cancel' : mode === 'board' ? 'New ticket' : 'New work item'}</Button>}
    </Stack>
    <Stack direction="row" gap={1} flexWrap="wrap">
      <TextField select size="small" label="Assignee" value={assignee} onChange={event => setAssignee(event.target.value)} sx={{ minWidth: 145 }}>
        <MenuItem value="">All assignees</MenuItem><MenuItem value="unassigned">Unassigned</MenuItem>
        {members.map(member => <MenuItem key={member.id} value={member.user_id}>{member.display_name}</MenuItem>)}
      </TextField>
      <TextField select size="small" label="Priority" value={priority} onChange={event => setPriority(event.target.value)} sx={{ minWidth: 120 }}>
        <MenuItem value="">All priorities</MenuItem>{priorities.map(value => <MenuItem key={value} value={value}>{display(value)}</MenuItem>)}
      </TextField>
      <TextField select size="small" label="Severity" value={severity} onChange={event => setSeverity(event.target.value)} sx={{ minWidth: 120 }}>
        <MenuItem value="">All severities</MenuItem>{severities.map(value => <MenuItem key={value} value={value}>{display(value)}</MenuItem>)}
      </TextField>
      <TextField select size="small" label="Category" value={category} onChange={event => setCategory(event.target.value)} sx={{ minWidth: 130 }}>
        <MenuItem value="">All categories</MenuItem>{categories.data?.map(value => <MenuItem key={value.id} value={value.id}>{value.name}</MenuItem>)}
      </TextField>
      <TextField select size="small" label="Sort by" value={sort} onChange={event => setSort(event.target.value)} sx={{ minWidth: 135 }}>
        <MenuItem value="recent">Newest first</MenuItem><MenuItem value="priority">Priority</MenuItem><MenuItem value="severity">Severity</MenuItem>
      </TextField>
      <Button onClick={() => setArchived(value => !value)}>{archived ? 'Show active' : 'Show archived'}</Button>
    </Stack>
    {creating && <Panel title={creating === 'board' ? 'New ticket' : 'New work item'}><ItemForm ticketOnly={creating === 'board'} projectId={project.id} onCreated={item => { setCreating(null); navigate(workItemsUrl(mode, item.id)); }} /></Panel>}
    <Feedback error={records.error} loading={records.isPending}>
      {!shown.length && <Alert severity="info">{search || assignee || priority || severity || category ? 'No work items match your filters.' : 'No work items to display.'}</Alert>}
      {mode === 'board' ? <TicketBoard key={String(archived)} items={shown} actor={actor} manages={manages} itemMeta={itemMeta} refresh={records.refetch} /> : !!shown.length && <Panel>
        {shown.map(item => <div className="data-row" key={item.id}><Button component={Link} to={workItemsUrl(mode, item.id)}>{item.title}</Button><Typography variant="body2">{itemMeta(item)}</Typography><Status value={item.status} /></div>)}
      </Panel>}
    </Feedback>
  </Stack>;
}
