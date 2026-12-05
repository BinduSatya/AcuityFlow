import { Button, Stack } from '@mui/material';
import ArrowForwardRoundedIcon from '@mui/icons-material/ArrowForwardRounded';
import AssignmentIndOutlinedIcon from '@mui/icons-material/AssignmentIndOutlined';
import CheckCircleOutlineRoundedIcon from '@mui/icons-material/CheckCircleOutlineRounded';
import FactCheckOutlinedIcon from '@mui/icons-material/FactCheckOutlined';
import HighlightOffRoundedIcon from '@mui/icons-material/HighlightOffRounded';
import HourglassEmptyRoundedIcon from '@mui/icons-material/HourglassEmptyRounded';
import TaskAltRoundedIcon from '@mui/icons-material/TaskAltRounded';
import { Link } from 'react-router-dom';
import { type Actor, type Project, type WorkItem, can, display, EmptyState, Feedback, Panel, StatCard, Status, statusTone, tone, useList } from './native';
import { NativeEntries, NativeNotifications } from './NativeEntries';

type Entry = { id: string; user_id: string; state: string; kind: string; business_date: string; project_id: string | null };

export function MyWork({ actor, project }: { actor: Actor; project?: Project }) {
  const items = useList<WorkItem>(`/projects/${project?.id}/my-work-items`, !!project);
  const entries = useList<Entry>('/work-entries');
  const ownEntries = entries.data?.filter(row => row.user_id === actor.userId && (!project || !row.project_id || row.project_id === project.id)) || [];
  const open = items.data?.filter(item => item.status !== 'done' && item.status !== 'cancelled') || [];
  const count = (state: string) => ownEntries.filter(row => row.state === state).length;
  return <Stack spacing={3}>
    {entries.error && <Feedback error={entries.error} onRetry={() => { void entries.refetch(); }} />}
    <div className="metric-grid">
      <StatCard label="Assigned to you" value={project && !items.isPending && !items.error ? open.length : '—'} detail="Open items in this project" icon={AssignmentIndOutlinedIcon} color="indigo" />
      <StatCard label="Awaiting approval" value={!entries.isPending && !entries.error ? count('submitted') : '—'} detail="Entries you submitted" icon={HourglassEmptyRoundedIcon} color="amber" />
      <StatCard label="Approved" value={!entries.isPending && !entries.error ? count('approved') : '—'} detail="Entries in this scope" icon={CheckCircleOutlineRoundedIcon} color="emerald" />
      <StatCard label="Rejected" value={!entries.isPending && !entries.error ? count('rejected') : '—'} detail="Need a correction" icon={HighlightOffRoundedIcon} color="rose" />
    </div>
    {project && <Panel title="Assigned work" subtitle={`Open items assigned to you in ${project.name}`} icon={AssignmentIndOutlinedIcon} badge={open.length}>
      <Feedback error={items.error} loading={items.isPending} variant="work" onRetry={() => { void items.refetch(); }}>
        {open.length ? <div className="list">{open.slice(0, 8).map(item => <Link className="list-row" key={item.id} to={`/work-items/${item.id}`}>
          <span className="dot" style={tone(statusTone[item.status] || 'slate')} />
          <span className="grow"><div className="title">{item.title}</div><div className="sub">{[display(item.kind), item.priority && `${display(item.priority)} priority`, item.due_date && `Due ${item.due_date}`].filter(Boolean).join(' · ')}</div></span>
          <Status value={item.status} />
        </Link>)}
          {open.length > 8 && <Button component={Link} to="/work-items?view=list" endIcon={<ArrowForwardRoundedIcon />} sx={{ alignSelf: 'flex-start' }}>See all {open.length}</Button>}
        </div> : <EmptyState icon={TaskAltRoundedIcon} title="You're all caught up">No open work items are assigned to you in this project.</EmptyState>}
      </Feedback>
    </Panel>}
    {can(actor, 'work.read') && <NativeEntries actor={actor} project={project} members={[]} manages={false} ownOnly />}
  </Stack>;
}

export function ActionCenter({ actor, project, manages }: { actor: Actor; project?: Project; manages: boolean }) {
  const entries = useList<Entry>('/work-entries', can(actor, 'work.read'));
  const pending = entries.data?.filter(row => row.state === 'submitted' && row.user_id !== actor.userId &&
    (row.project_id ? row.project_id === project?.id && manages : actor.roles.includes('ADMIN'))) || [];
  const kinds = [...new Set(pending.map(row => row.kind))];
  return <Stack spacing={3}>
    {can(actor, 'work.approve') && <Panel title="Pending entry approvals" subtitle="Entries from your team waiting for your decision" icon={FactCheckOutlinedIcon} badge={entries.isPending || entries.error ? '—' : pending.length}
      action={pending.length ? <Button component={Link} to="/work-entries" variant="contained" endIcon={<ArrowForwardRoundedIcon />}>Review entries</Button> : undefined}>
      <Feedback error={entries.error} loading={entries.isPending} variant="entries" onRetry={() => { void entries.refetch(); }}>
        {pending.length ? <Stack direction="row" gap={1} flexWrap="wrap">
          {kinds.map(kind => <span key={kind} className="pill tone" style={tone('amber')}>{pending.filter(row => row.kind === kind).length} × {display(kind)}</span>)}
        </Stack> : <EmptyState icon={TaskAltRoundedIcon} title="No approvals waiting">Submitted entries in this scope will show up here.</EmptyState>}
      </Feedback>
    </Panel>}
    <NativeNotifications />
  </Stack>;
}
