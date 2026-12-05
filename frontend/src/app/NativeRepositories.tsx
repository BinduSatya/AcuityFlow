import { Alert, Button, Stack, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { type Actor, type Project, can, EmptyState, Feedback, Panel, SkeletonScreen, Status, tone, useList, useRecord } from './native';
import AccountTreeOutlinedIcon from '@mui/icons-material/AccountTreeOutlined';
import ArrowBackRoundedIcon from '@mui/icons-material/ArrowBackRounded';
import FolderOutlinedIcon from '@mui/icons-material/FolderOutlined';
import SettingsOutlinedIcon from '@mui/icons-material/SettingsOutlined';
import SyncRoundedIcon from '@mui/icons-material/SyncRounded';
import { groupRepositories, type GitHubAccountRepository, type GitHubAccountStatus, type RepositoryConnection } from './repositoryModel';

const path = '/integrations/github/connections';

function Freshness({ value, polling }: { value: string | null; polling: boolean }) {
  return <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12.5, color: 'var(--af-secondary)' }}><SyncRoundedIcon sx={{ fontSize: 16 }} />
    {value ? `Synced ${new Date(value).toLocaleString()}` : polling ? 'Initial sync pending' : 'Polling disabled'}</span>;
}

export default function NativeRepositories({ actor, projects, repositoryKey }: { actor: Actor; projects: Project[]; repositoryKey?: string }) {
  const [search, setSearch] = useState('');
  const connections = useList<RepositoryConnection>(path);
  const account = useRecord<GitHubAccountStatus>('/github/status', !repositoryKey);
  const personal = useRecord<GitHubAccountRepository[]>('/github/repositories', !repositoryKey && account.data?.authorized === true);
  const repositories = groupRepositories(connections.data || []);
  const mapped = new Set(repositories.map(repository => repository.key));
  const personalOnly = (personal.data || []).filter(repository => !mapped.has('github:' + repository.id));
  const projectName = (id: string) => projects.find(project => project.id === id)?.name || 'Permitted project';
  const shownRepositories = repositories.filter(repository => `${repository.name} ${repository.connections.map(connection => projectName(connection.project_id)).join(' ')}`.toLocaleLowerCase().includes(search.toLocaleLowerCase()));
  const selected = repositories.find(repository => repository.key === repositoryKey || encodeURIComponent(repository.key) === repositoryKey);

  if (connections.isPending) return <SkeletonScreen variant="repositories" />;
  if (repositoryKey && connections.error) return <Feedback error={connections.error} />;
  if (repositoryKey && !selected) return <Alert severity="warning">Repository unavailable or you do not have access.</Alert>;

  const admin = can(actor, 'integration.manage') && actor.roles.includes('ADMIN');
  if (selected) return <Stack spacing={2.5}>
    <Button component={Link} to="/repositories" startIcon={<ArrowBackRoundedIcon />} sx={{ alignSelf: 'flex-start' }}>All repositories</Button>
    <div className="sprint-hero">
      <Stack direction="row" gap={2} alignItems="center">
        <span className="row-icon" style={{ ...tone('indigo'), width: 48, height: 48 }}><AccountTreeOutlinedIcon /></span>
        <div><h2 className="breakable">{selected.name}</h2>
          <Typography variant="body2" color="text.secondary">GitHub repository · {selected.connections.length} permitted project {selected.connections.length === 1 ? 'mapping' : 'mappings'}</Typography></div>
      </Stack>
      <Freshness value={selected.lastSuccessAt} polling={selected.connections.some(connection => connection.poll_enabled)} />
    </div>
    <Panel title="Project mappings" subtitle="Projects that receive data from this repository" icon={FolderOutlinedIcon} badge={selected.connections.length}>
      <div className="list">{selected.connections.map(connection => <div className="list-row" key={connection.id}>
        <span className="row-icon"><FolderOutlinedIcon /></span>
        <div className="grow"><div className="title">{projectName(connection.project_id)}</div><div className="sub">Connection {connection.id}</div></div>
        <Status value={connection.state} />
      </div>)}</div>
    </Panel>
    {admin && <Button component={Link} to="/integrations/github" variant="outlined" startIcon={<SettingsOutlinedIcon />} sx={{ alignSelf: 'flex-start' }}>Manage GitHub connections</Button>}
    <Alert severity="info">Issue, pull request, commit and CI views will appear when the API supplies authorized repository records.</Alert>
  </Stack>;

  return <Stack spacing={2.5}>
    <Stack direction="row" justifyContent="space-between" alignItems="center" gap={2} flexWrap="wrap">
      <Typography variant="body2" color="text.secondary">{connections.error ? 'Repository list unavailable' : `${repositories.length} ${repositories.length === 1 ? 'repository' : 'repositories'} · each appears once across its project mappings`}</Typography>
      <Button component={Link} to="/integrations/github" variant="outlined" startIcon={<SettingsOutlinedIcon />}>
        {account.data?.authorized ? 'Manage GitHub connections' : account.isPending || account.error ? 'GitHub settings' : 'Connect GitHub'}
      </Button>
    </Stack>
    <TextField size="small" label="Search repositories" value={search} onChange={event => setSearch(event.target.value)} sx={{ maxWidth: 380 }} />
    <Feedback error={connections.error}>
    {!shownRepositories.length ? <EmptyState icon={AccountTreeOutlinedIcon} title={search ? 'No matching repositories' : 'No project repositories'}>{search ? 'Try a different repository or project name.' : admin ? 'Select a project and open Integrations → GitHub to map a repository.' : 'No repositories are mapped to projects you can access.'}</EmptyState>
      : <div className="list">{shownRepositories.map(repository => {
        const projectsFor = [...new Set(repository.connections.map(connection => projectName(connection.project_id)))];
        return <Link className="list-row repository-row" key={repository.key} to={`/repositories/${encodeURIComponent(repository.key)}`}>
          <span className="row-icon"><AccountTreeOutlinedIcon /></span>
          <span className="grow"><strong className="title">{repository.name}</strong><span className="sub">{projectsFor.join(' · ')}</span></span>
          <Freshness value={repository.lastSuccessAt} polling={repository.connections.some(connection => connection.poll_enabled)} />
          <Status value={repository.connections.some(connection => connection.state === 'active') ? 'active' : repository.connections[0].state} />
        </Link>;
      })}</div>}
    </Feedback>
    {account.data?.authorized && <Feedback loading={personal.isPending} error={personal.error}>
      {!!personalOnly.length && <Stack spacing={1.5}>
        <Typography variant="h6" component="h2">Other repositories from your GitHub account</Typography>
        <div className="list">
          {personalOnly.map(repository => <Link className="list-row repository-row" key={repository.id} to={'/integrations/github?repository=' + repository.id}>
            <span className="row-icon"><AccountTreeOutlinedIcon /></span><span className="grow"><strong className="title">{repository.fullName}</strong><span className="sub">Available from your GitHub account</span></span>
          </Link>)}
        </div>
      </Stack>}
    </Feedback>}
  </Stack>;
}
