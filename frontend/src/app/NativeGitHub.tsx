import { Alert, Button, Checkbox, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, write } from '../api/client';
import { type Project, type WorkItem, display, Feedback, Panel, Status, useChange, useList, useRecord } from './native';
import { type Actor, can } from './native';
import NativeGitHubAccount from './NativeGitHubAccount';

type Connection = { id: string; project_id: string; repository: string; repository_id: string; state: string; version: number; poll_enabled: boolean; write_enabled: boolean; last_success_at: string | null };
type OrgRepository = { id: number; fullName: string; url: string; private: boolean; defaultBranch: string; installationId: number };
type Conflict = { id: string; state: string; version: number; item_id: string; fields: string[]; provider_updated_at: string; resolution: { choice: string } | null };
type SyncRun = { run_id: string; state: string; pages: number; completed_pages: number; error?: string };
type OutboundRun = { id: string; state: string; last_error?: string; result?: { item_id: string; issue_number: number } };
const connectionsPath = '/integrations/github/connections';
const repositoriesPath = '/integrations/github/repositories';

function pending(state?: string) {
  return !state || state === 'pending' || state === 'running';
}

function ConnectRepository({ project }: { project: Project }) {
  const [repository, setRepository] = useState('');
  const [id, setId] = useState('');
  const [poll, setPoll] = useState(true);
  const [outbound, setOutbound] = useState(false);
  const change = useChange();
  const repos = useRecord<OrgRepository[]>(repositoriesPath);
  const orgRepos = Array.isArray(repos.data) ? repos.data : [];
  const selectedRepoId = orgRepos.some(repo => String(repo.id) === id) ? id : '';

  return <Panel title="Connect a repository">
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {repos.error && <Alert severity="info">Installed GitHub repositories are unavailable: {repos.error.message}. You can enter a permitted repository name and numeric GitHub repository ID manually.</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => {
      event.preventDefault();
      change.mutate(async () => {
        await write(connectionsPath, 'POST', {
          project_id: project.id, full_name: repository.trim(), repository_id: Number(id),
          poll_enabled: poll, write_enabled: outbound,
        });
        setRepository(''); setId('');
      });
    }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2} alignItems={{ sm: 'center' }}>
        {orgRepos.length > 0 && (
          <TextField
            select
            label="Organisation repository"
            value={selectedRepoId}
            onChange={event => {
              const chosen = orgRepos.find(repo => String(repo.id) === event.target.value);
              if (chosen) {
                setRepository(chosen.fullName);
                setId(String(chosen.id));
              }
            }}
            sx={{ minWidth: 260, flexGrow: 1 }}
          >
            <MenuItem value="" disabled>Select a repository</MenuItem>
            {orgRepos.map(repo => (
              <MenuItem key={repo.id} value={String(repo.id)}>
                {repo.fullName}{repo.private ? ' (private)' : ''}
              </MenuItem>
            ))}
          </TextField>
        )}
        <Button size="small" variant="outlined" onClick={() => void repos.refetch()} disabled={repos.isFetching} sx={{ alignSelf: { xs: 'flex-start', sm: 'center' } }}>
          {repos.isFetching ? 'Refreshing…' : 'Refresh repositories'}
        </Button>
      </Stack>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField label="Repository (owner/name)" value={repository} onChange={event => setRepository(event.target.value)} required />
        <TextField label="Repository ID" value={id} onChange={event => setId(event.target.value)} required slotProps={{ htmlInput: { inputMode: 'numeric', pattern: '[0-9]+' } }} />
      </Stack>
      <FormControlLabel label="Enable GitHub polling" control={<Checkbox checked={poll} onChange={event => setPoll(event.target.checked)} />} />
      <FormControlLabel label="Allow users to send work to GitHub" control={<Checkbox checked={outbound} onChange={event => setOutbound(event.target.checked)} />} />
      <Button type="submit" variant="contained" sx={{ alignSelf: 'flex-start' }} disabled={change.isPending || !repository.trim() || !Number.isSafeInteger(Number(id)) || Number(id) < 1}>Connect repository</Button>
    </Stack>
  </Panel>;
}

function ConnectionSettings({ connection }: { connection: Connection }) {
  const [poll, setPoll] = useState(connection.poll_enabled);
  const [outbound, setOutbound] = useState(connection.write_enabled);
  const [reason, setReason] = useState('');
  const change = useChange();
  return <Stack component="form" spacing={1} onSubmit={event => {
    event.preventDefault();
    change.mutate(() => write(`${connectionsPath}/${connection.id}`, 'PATCH', {
      version: connection.version, poll_enabled: poll, write_enabled: outbound, reason: reason.trim(),
    }));
  }}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <FormControlLabel label="Enable GitHub polling" control={<Checkbox checked={poll} onChange={event => setPoll(event.target.checked)} />} />
    <FormControlLabel label="Allow users to send work to GitHub" control={<Checkbox checked={outbound} onChange={event => setOutbound(event.target.checked)} />} />
    {(poll !== connection.poll_enabled || outbound !== connection.write_enabled) && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
      <TextField size="small" required label="Reason" value={reason} onChange={event => setReason(event.target.value)} />
      <Button type="submit" variant="contained" disabled={change.isPending || !reason.trim()}>Save sync settings</Button>
    </Stack>}
  </Stack>;
}

function InboundSync({ connection }: { connection: Connection }) {
  const [runId, setRunId] = useState('');
  const [full, setFull] = useState(false);
  const change = useChange();
  const queries = useQueryClient();
  const path = `${connectionsPath}/${connection.id}/sync`;
  const status = useQuery({ queryKey: [path, runId], queryFn: ({ signal }) => api<SyncRun>(`${path}/${runId}`, { signal }),
    enabled: !!runId, refetchInterval: query => query.state.status !== 'error' && pending(query.state.data?.state) ? 1500 : false });
  const state = status.data?.state;
  useEffect(() => {
    if (state === 'succeeded') {
      const workItemsPath = `/projects/${connection.project_id}/work-items`;
      void queries.invalidateQueries({ queryKey: [connectionsPath] });
      void queries.invalidateQueries({
        predicate: ({ queryKey: [key] }) => typeof key === 'string' &&
          (key === workItemsPath || key.startsWith(workItemsPath + '?')),
      });
    }
  }, [state, connection.project_id, queries]);

  return <Stack spacing={1}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Typography variant="subtitle2">Import issues</Typography>
    {connection.last_success_at && <Typography color="text.secondary" variant="body2">Last successful poll · {new Date(connection.last_success_at).toLocaleString()}</Typography>}
    <Stack direction="row" gap={1} flexWrap="wrap">
      <FormControlLabel label="Full reconciliation" control={<Checkbox checked={full} onChange={event => setFull(event.target.checked)} />} />
      <Button variant="outlined" disabled={!connection.poll_enabled || change.isPending || (!!runId && status.isPending) || state === 'running' || state === 'pending'} onClick={() => change.mutate(async () => {
        const result = await write<{ run_id: string }>(path, 'POST', { full });
        setRunId(result.run_id);
      })}>Poll GitHub now</Button>
    </Stack>
    {runId && <Feedback error={status.error} loading={status.isPending}>{status.data && <Stack direction="row" gap={1} flexWrap="wrap">
      <Status value={status.data.state} /><Typography>{status.data.completed_pages} of {status.data.pages} pages processed{status.data.error && ` · ${display(status.data.error)}`}</Typography>
    </Stack>}</Feedback>}
  </Stack>;
}

function ConflictForm({ conflict, path }: { conflict: Conflict; path: string }) {
  const [reason, setReason] = useState('');
  const change = useChange();
  function resolve(choice: string) {
    change.mutate(() => write(`${path}/${conflict.id}/resolve`, 'POST', { choice, version: conflict.version, reason: reason.trim() }));
  }
  return <Stack spacing={1}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <TextField size="small" label="Resolution reason" value={reason} onChange={event => setReason(event.target.value)} required />
    <Stack direction="row" gap={1} flexWrap="wrap">
      <Button disabled={change.isPending || !reason.trim()} onClick={() => resolve('keep_local')}>Keep local changes</Button>
      <Button disabled={change.isPending || !reason.trim()} onClick={() => resolve('use_provider')}>Use GitHub version</Button>
    </Stack>
  </Stack>;
}

function ConnectionConflicts({ connection }: { connection: Connection }) {
  const path = `${connectionsPath}/${connection.id}/conflicts`;
  const records = useRecord<Conflict[]>(path);
  return <Stack spacing={1}>
    <Stack direction="row" alignItems="center" justifyContent="space-between"><Typography variant="subtitle2">Issue conflicts</Typography><Button size="small" onClick={() => records.refetch()}>Refresh conflicts</Button></Stack>
    <Feedback error={records.error} loading={records.isPending}>
      {!records.data?.length && <Typography color="text.secondary" variant="body2">No conflicts to display.</Typography>}
      {records.data?.map(conflict => <Stack key={conflict.id} spacing={1} sx={{ borderTop: 1, borderColor: 'divider', p: 1 }}>
        <Stack direction="row" flexWrap="wrap" gap={1} alignItems="center">
          <Status value={conflict.state} /><Typography>{conflict.fields?.map(display).join(', ') || 'Issue fields'}</Typography>
          {conflict.resolution && <Typography>{display(conflict.resolution.choice)}</Typography>}
        </Stack>
        {conflict.state === 'awaiting_resolution' && <ConflictForm conflict={conflict} path={path} />}
      </Stack>)}
    </Feedback>
  </Stack>;
}

export function OutboundIssue({ item }: { item: WorkItem }) {
  const [connectionId, setConnectionId] = useState('');
  const [job, setJob] = useState<{ id: string; connectionId: string }>();
  const change = useChange();
  const records = useList<Connection>(connectionsPath);
  const writable = records.data?.filter(row => row.project_id === item.project_id && row.state === 'active' && row.write_enabled) || [];
  const connection = writable.find(row => row.id === connectionId) || writable[0];
  const path = job ? `${connectionsPath}/${job.connectionId}/outbound/${job.id}` : '';
  const status = useQuery({ queryKey: [path], queryFn: ({ signal }) => api<OutboundRun>(path, { signal }),
    enabled: !!job, refetchInterval: query => query.state.status !== 'error' && pending(query.state.data?.state) ? 1500 : false });
  if (!connection) return null;
  return <Panel title="GitHub sync">
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
      <TextField size="small" select label="Repository" value={connection.id} onChange={event => setConnectionId(event.target.value)} sx={{ minWidth: 230 }}>
        {writable.map(row => <MenuItem key={row.id} value={row.id}>{row.repository}</MenuItem>)}
      </TextField>
      <Button variant="outlined" disabled={change.isPending || (!!job && !status.isError && pending(status.data?.state))} onClick={() => change.mutate(async () => {
        const result = await write<OutboundRun>(`${connectionsPath}/${connection.id}/work-items/${item.id}/sync`, 'POST', { version: item.version });
        setJob({ id: result.id, connectionId: connection.id });
      })}>Sync issue to GitHub</Button>
    </Stack>
    {job && <Feedback error={status.error} loading={status.isPending}>
      {status.data && <Stack direction="row" gap={1} flexWrap="wrap">
        <Status value={status.data.state} />
        {status.data.result?.issue_number != null && <Typography>Issue #{status.data.result.issue_number}</Typography>}
        {status.data.last_error && <Typography>{display(status.data.last_error)}</Typography>}
        {status.data.state === 'awaiting_resolution' && <Typography>Review this conflict in Integrations → GitHub.</Typography>}
      </Stack>}
    </Feedback>}
  </Panel>;
}

export default function NativeGitHub({ actor, project }: { actor: Actor; project?: Project }) {
  const manages = can(actor, 'integration.manage') && actor.roles.includes('ADMIN');
  const records = useList<Connection>(connectionsPath, !!project && manages);

  return <Stack spacing={2}>
    <NativeGitHubAccount />
    {manages && !project && <Alert severity="info">Create or select a project to configure GitHub.</Alert>}
    {manages && project && <>
    <Alert severity="info">
      Map a repository to the selected project and run an issue import. Imported issues appear in Work Items and can be added to a sprint from Sprints.
    </Alert>
    <ConnectRepository key={project.id} project={project} />
    <Feedback error={records.error} loading={records.isPending}>
      {records.data?.filter(connection => connection.project_id === project.id).map(connection => <Panel key={connection.id} title={connection.repository}>
        <Stack direction="row" spacing={1} alignItems="center"><Status value={connection.state} /><Typography variant="body2">Repository ID {connection.repository_id}</Typography></Stack>
        <Button component={Link} to={`/repositories/${encodeURIComponent(`github:${connection.repository_id}`)}`} sx={{ alignSelf: 'flex-start' }}>Open repository workspace</Button>
        <Typography variant="body2" className="breakable">Webhook path · /api/v2{connectionsPath}/{connection.id}/webhook</Typography>
        <ConnectionSettings key={`${connection.id}:${connection.version}`} connection={connection} />
        <InboundSync connection={connection} />
        <ConnectionConflicts connection={connection} />
      </Panel>)}
    </Feedback>
    </>}
  </Stack>;
}
