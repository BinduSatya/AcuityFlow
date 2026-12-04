import { Alert, Button, Skeleton, Stack, Typography } from '@mui/material';
import { Link } from 'react-router-dom';
import { type Actor, type Project, can, Feedback, Panel, Status, useList } from './native';
import { groupRepositories, type RepositoryConnection } from './repositoryModel';

const path = '/integrations/github/connections';

function Freshness({ value, polling }: { value: string | null; polling: boolean }) {
  if (value) return <Typography variant="body2" color="text.secondary">Last successful sync: {new Date(value).toLocaleString()}</Typography>;
  return <Typography variant="body2" color="text.secondary">{polling ? 'Initial sync pending' : 'Polling disabled'}</Typography>;
}

export default function NativeRepositories({ actor, projects, repositoryKey }: { actor: Actor; projects: Project[]; repositoryKey?: string }) {
  const connections = useList<RepositoryConnection>(path);
  const repositories = groupRepositories(connections.data || []);
  const projectName = (id: string) => projects.find(project => project.id === id)?.name || 'Permitted project';
  const selected = repositories.find(repository => repository.key === repositoryKey || encodeURIComponent(repository.key) === repositoryKey);

  if (connections.isPending) return <Stack spacing={1} aria-label="Loading repositories"><Skeleton height={52} /><Skeleton height={64} /><Skeleton height={64} /></Stack>;
  if (connections.error) return <Feedback error={connections.error} />;
  if (repositoryKey && !selected) return <Alert severity="warning">Repository unavailable or you do not have access.</Alert>;

  if (selected) return <Stack spacing={2}>
    <Button component={Link} to="/repositories" sx={{ alignSelf: 'flex-start' }}>Back to repositories</Button>
    <Panel title={selected.name}>
      <Typography variant="body2" color="text.secondary">GitHub repository · {selected.connections.length} permitted project {selected.connections.length === 1 ? 'mapping' : 'mappings'}</Typography>
      <Freshness value={selected.lastSuccessAt} polling={selected.connections.some(connection => connection.poll_enabled)} />
    </Panel>
    <Panel title="Project mappings">
      {selected.connections.map(connection => <div className="data-row" key={connection.id}>
        <Stack><Typography>{projectName(connection.project_id)}</Typography><Typography variant="body2" color="text.secondary">Connection {connection.id}</Typography></Stack>
        <Status value={connection.state} />
      </div>)}
    </Panel>
    {can(actor, 'integration.manage') && actor.roles.includes('ADMIN') && <Button component={Link} to="/github" variant="outlined" sx={{ alignSelf: 'flex-start' }}>Manage GitHub connections</Button>}
    <Alert severity="info">Issue, pull request, commit and CI views will appear when the API supplies authorized repository records.</Alert>
  </Stack>;

  return <Stack spacing={2}>
    <Typography variant="body2" color="text.secondary">Repositories connected to projects you can access. Each repository appears once across its permitted project mappings.</Typography>
    {!repositories.length ? <Alert severity="info">{actor.roles.includes('ADMIN') ? 'No GitHub repositories are connected yet. Select a project and open GitHub settings to connect one.' : 'No repositories are available to your account.'}</Alert>
      : <Panel title={`${repositories.length} ${repositories.length === 1 ? 'repository' : 'repositories'}`}>
        <div className="table-scroll"><table className="workspace-table repository-table"><thead><tr><th scope="col">Repository</th><th scope="col">Permitted projects</th><th scope="col">Connection</th><th scope="col">Freshness</th></tr></thead><tbody>
          {repositories.map(repository => <tr key={repository.key}>
            <td><Button component={Link} to={`/repositories/${encodeURIComponent(repository.key)}`}>{repository.name}</Button></td>
            <td>{[...new Set(repository.connections.map(connection => projectName(connection.project_id)))].join(', ')}</td>
            <td><Status value={repository.connections.some(connection => connection.state === 'active') ? 'active' : repository.connections[0].state} /></td>
            <td><Freshness value={repository.lastSuccessAt} polling={repository.connections.some(connection => connection.poll_enabled)} /></td>
          </tr>)}
        </tbody></table></div>
      </Panel>}
    {can(actor, 'integration.manage') && actor.roles.includes('ADMIN') && <Button component={Link} to="/github" variant="outlined" sx={{ alignSelf: 'flex-start' }}>Manage GitHub connections</Button>}
  </Stack>;
}
