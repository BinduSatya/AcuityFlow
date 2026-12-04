import { Alert, Button, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { lazy, Suspense, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { write } from '../api/client';
import { type Actor, type Membership, type Project, type Sprint, type WorkItem, type WorkStatus, businessDate, can, display, Feedback, Panel, Status, useChange, useList, useRecord } from './native';

const OutboundIssue = lazy(() => import('./NativeGitHub').then(module => ({ default: module.OutboundIssue })));

const states: WorkStatus[] = ['open', 'in_progress', 'blocked', 'done', 'cancelled'];

export function Overview({ project, actor }: { project: Project; actor: Actor }) {
  const work = useList<WorkItem>(`/projects/${project.id}/work-items`);
  const sprints = useList<Sprint>(`/projects/${project.id}/sprints`);
  const active = sprints.data?.find(sprint => sprint.state === 'active');
  const blocked = work.data?.filter(item => item.status === 'blocked') || [];
  const overdue = work.data?.filter(item => item.due_date && item.due_date < businessDate(project.timezone) && !['done', 'cancelled'].includes(item.status)) || [];
  return <Stack spacing={2}>
    <Typography variant="body2" color="text.secondary">{project.name} · Business timezone: {project.timezone} · Counts from visible project records</Typography>
    <Feedback error={work.error || sprints.error} loading={work.isPending || sprints.isPending}>
      <div className="metric-grid">{[
        ['Work items', work.data?.length],
        ['In progress', work.data?.filter(item => item.status === 'in_progress').length],
        ['Blocked', blocked.length],
        ['Overdue', overdue.length],
      ].map(([label, count]) => <div className="metric-card" key={label}><div className="metric-label">{label}</div><div className="metric-value">{count}</div></div>)}</div>
      <Panel title="Needs attention">
        {blocked.length ? blocked.slice(0, 5).map(item => <div className="data-row" key={item.id}><Button component={Link} to={`/work-items/${item.id}`}>{item.title}</Button><Status value={item.status} /></div>)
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
  assignments: { id: string; user_id: string; valid_to: string | null }[];
  links: { id: string; related_id: string; kind: string }[];
  comments: { id: string; body: string; author_id: string | null; posted_at: string }[];
};

function ItemForm({ item, projectId, onCreated }: { item?: WorkItem; projectId: string; onCreated?: (item: WorkItem) => void }) {
  const [title, setTitle] = useState(item?.title || '');
  const [description, setDescription] = useState(item?.description || '');
  const [due, setDue] = useState(item?.due_date || '');
  const [state, setState] = useState<WorkStatus>(item?.status || 'open');
  const [kind, setKind] = useState('ticket');
  const change = useChange();

  function submit() {
    const fields = { title: title.trim(), description: description || null, due_date: due || null };
    change.mutate(async () => {
      if (item) return write(`/work-items/${item.id}`, 'PATCH', { ...fields, status: state, version: item.version });
      const created = await write<WorkItem>(`/projects/${projectId}/work-items`, 'POST', { ...fields, kind });
      onCreated?.(created);
      return created;
    });
  }

  return <Stack component="form" spacing={2} onSubmit={event => { event.preventDefault(); submit(); }}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <TextField label="Title" required value={title} onChange={event => setTitle(event.target.value)} slotProps={{ htmlInput: { maxLength: 160 } }} />
    <TextField label="Description" multiline minRows={2} value={description} onChange={event => setDescription(event.target.value)} />
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
      {item ? <TextField select label="Status" value={state} onChange={event => setState(event.target.value as WorkStatus)} sx={{ minWidth: 170 }}>
        {states.map(value => <MenuItem value={value} key={value}>{display(value)}</MenuItem>)}
      </TextField> : <TextField select label="Type" value={kind} onChange={event => setKind(event.target.value)} sx={{ minWidth: 150 }}>
        <MenuItem value="ticket">Ticket</MenuItem><MenuItem value="action">Action</MenuItem>
      </TextField>}
      <TextField type="date" label="Due date" value={due} onChange={event => setDue(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
      <Button type="submit" variant="contained" disabled={change.isPending || !title.trim()}>{item ? 'Save changes' : 'Create work item'}</Button>
    </Stack>
  </Stack>;
}

function ItemDetails({ item, actor, manages, members, items }: { item: WorkDetail; actor: Actor; manages: boolean; members: Membership[]; items: WorkItem[] }) {
  const [comment, setComment] = useState('');
  const [person, setPerson] = useState('');
  const [related, setRelated] = useState('');
  const [linkKind, setLinkKind] = useState('depends_on');
  const change = useChange();
  const editable = can(actor, 'work.write');
  const assigned = item.assignments.filter(assignment => !assignment.valid_to || new Date(assignment.valid_to).getTime() > Date.now());
  const canEdit = editable && (manages || actor.userId === item.creator_id || assigned.some(assignment => assignment.user_id === actor.userId));
  const memberName = (id: string) => members.find(member => member.user_id === id)?.display_name || id;
  const prefix = `/work-items/${item.id}`;

  return <Stack spacing={2}>
    <Panel title={item.title}>
      <Stack direction="row" spacing={1} alignItems="center"><Status value={item.status} /><Typography>{display(item.kind)}</Typography></Stack>
      {item.description && <Typography sx={{ whiteSpace: 'pre-wrap' }}>{item.description}</Typography>}
      {item.due_date && <Typography variant="body2">Due {item.due_date}</Typography>}
      {canEdit && <ItemForm key={item.version} item={item} projectId={item.project_id} />}
    </Panel>
    {canEdit && item.kind === 'ticket' && <Suspense fallback={<Feedback loading />}><OutboundIssue item={item} /></Suspense>}
    <Panel title="Assignments and links">
      {change.error && <Alert severity="error">{change.error.message}</Alert>}
      <Typography>{assigned.length ? assigned.map(assignment => memberName(assignment.user_id)).join(', ') : 'No active assignees'}</Typography>
      {item.links.map(link => <Typography key={link.id}>{display(link.kind)} · <Link to={`/tickets/${link.related_id}`}>{items.find(row => row.id === link.related_id)?.title || link.related_id}</Link></Typography>)}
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
      {item.comments.map(entry => <div className="data-row" key={entry.id}><div><Typography variant="subtitle2">{entry.author_id ? memberName(entry.author_id) : 'GitHub'}</Typography><Typography sx={{ whiteSpace: 'pre-wrap' }}>{entry.body}</Typography></div><Typography variant="body2" color="text.secondary">{new Date(entry.posted_at).toLocaleString()}</Typography></div>)}
      {editable && <Stack component="form" direction={{ xs: 'column', sm: 'row' }} spacing={1} onSubmit={event => {
        event.preventDefault();
        change.mutate(async () => { await write(`${prefix}/comments`, 'POST', { body: comment.trim() }); setComment(''); });
      }}>
        <TextField label="Comment" size="small" fullWidth multiline value={comment} onChange={event => setComment(event.target.value)} />
        <Button type="submit" variant="contained" disabled={!comment.trim() || change.isPending}>Post comment</Button>
      </Stack>}
    </Panel>
  </Stack>;
}

export function WorkItems({ actor, project, manages, members, mode, itemId }: {
  actor: Actor; project: Project; manages: boolean; members: Membership[]; mode: string; itemId?: string;
}) {
  const records = useList<WorkItem>(`/projects/${project.id}/work-items`);
  const selected = useRecord<WorkDetail>(`/work-items/${itemId}`, !!itemId);
  const navigate = useNavigate();
  const [search, setSearch] = useState('');
  const [creating, setCreating] = useState(false);
  const items = records.data || [];
  const shown = items.filter(item => item.title.toLocaleLowerCase().includes(search.toLocaleLowerCase()));
  if (itemId) return <Stack spacing={2}>
    <Button component={Link} to={`/${mode}`} sx={{ alignSelf: 'flex-start' }}>Back to {mode}</Button>
    <Feedback error={selected.error} loading={selected.isPending}>
      {selected.data && <ItemDetails key={selected.data.id} item={selected.data} actor={actor} manages={manages} members={members} items={items} />}
    </Feedback>
  </Stack>;

  return <Stack spacing={2}>
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
      <TextField size="small" label="Search work items" value={search} onChange={event => setSearch(event.target.value)} />
      {can(actor, 'work.write') && <Button variant="contained" onClick={() => setCreating(open => !open)}>{creating ? 'Cancel' : 'New work item'}</Button>}
    </Stack>
    {creating && <Panel title="New work item"><ItemForm projectId={project.id} onCreated={item => { setCreating(false); navigate(`/${mode}/${item.id}`); }} /></Panel>}
    <Feedback error={records.error} loading={records.isPending}>
      {!shown.length && <Alert severity="info">{search ? 'No work items match your search.' : 'This project has no work items.'}</Alert>}
      {!!shown.length && (mode === 'board' ? <div className="board-grid" style={{ gridTemplateColumns: 'repeat(5, minmax(200px, 1fr))' }}>
        {states.map(state => <section key={state} className="board-column">
          <div className="board-column-header">{display(state)}<span>{shown.filter(item => item.status === state).length}</span></div>
          {shown.filter(item => item.status === state).map(item => <button className="board-ticket" key={item.id} onClick={() => navigate(`/${mode}/${item.id}`)}>
            <div className="board-ticket-title">{item.title}</div><div className="board-ticket-meta">{display(item.kind)}</div>
          </button>)}
        </section>)}
      </div> : <Panel title="Work items">
        {shown.map(item => <div className="data-row" key={item.id}><Button component={Link} to={`/${mode}/${item.id}`}>{item.title}</Button><Status value={item.status} /></div>)}
      </Panel>)}
    </Feedback>
  </Stack>;
}
