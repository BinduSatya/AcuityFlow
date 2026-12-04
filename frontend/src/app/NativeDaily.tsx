import { Alert, Button, Stack, Typography } from '@mui/material';
import { Link } from 'react-router-dom';
import { type Actor, type Project, type WorkItem, can, Feedback, Panel, Status, useList } from './native';
import { NativeEntries, NativeNotifications } from './NativeEntries';

type Entry = { id: string; user_id: string; state: string; kind: string; business_date: string; project_id: string | null };

export function MyWork({ actor, project }: { actor: Actor; project?: Project }) {
  const items = useList<WorkItem>(`/projects/${project?.id}/my-work-items`, !!project);
  const entries = useList<Entry>('/work-entries');
  const ownEntries = entries.data?.filter(row => row.user_id === actor.userId && (!project || !row.project_id || row.project_id === project.id)) || [];
  return <Stack spacing={2}>
    <Typography color="text.secondary">Submit a check-in, log work, or request leave. Your entries and their current approval states appear below.</Typography>
    {can(actor, 'work.read') && <NativeEntries actor={actor} project={project} members={[]} manages={false} ownOnly />}
    {project && <Panel title="Assigned work">
      <Feedback error={items.error} loading={items.isPending}>
      <Typography color="text.secondary">Items currently assigned to you in this project.</Typography>
        {items.data?.filter(item => item.status !== 'done' && item.status !== 'cancelled').slice(0, 8).map(item =>
          <div className="data-row" key={item.id}><Button component={Link} to={`/work-items/${item.id}`}>{item.title}</Button><Status value={item.status} /></div>)}
        {items.data?.length === 0 && <Typography color="text.secondary">No work items are currently assigned to you in this project.</Typography>}
      </Feedback>
    </Panel>}
    <Typography variant="body2" color="text.secondary">{ownEntries.length} work {ownEntries.length === 1 ? 'entry' : 'entries'} visible in this scope.</Typography>
  </Stack>;
}

export function ActionCenter({ actor, project, manages }: { actor: Actor; project?: Project; manages: boolean }) {
  const entries = useList<Entry>('/work-entries', can(actor, 'work.read'));
  const pending = entries.data?.filter(row => row.state === 'submitted' && row.user_id !== actor.userId &&
    (row.project_id ? row.project_id === project?.id && manages : actor.roles.includes('ADMIN'))) || [];
  return <Stack spacing={2}>
    <NativeNotifications />
    {can(actor, 'work.approve') && <Panel title="Pending entry approvals">
      <Feedback error={entries.error} loading={entries.isPending}>
        {pending.length ? <><Typography>{pending.length} submitted {pending.length === 1 ? 'entry needs' : 'entries need'} a decision.</Typography>
          <Button component={Link} to="/work-entries" sx={{ alignSelf: 'flex-start' }}>Review entries</Button></>
          : <Alert severity="info">No submitted entries are waiting in this scope.</Alert>}
      </Feedback>
    </Panel>}
  </Stack>;
}
