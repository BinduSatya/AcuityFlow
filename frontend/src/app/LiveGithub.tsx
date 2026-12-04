import { useEffect, useState } from 'react';
import { Alert, Box, Button, Card, CardContent, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { api } from '../api/client';

type Repository = { id: number; fullName: string; url: string; installationId: number };
type Item = { number: number; title: string; state: string; html_url: string; body?: string; pull_request?: unknown };
type Comment = { id: number; body: string; user?: { login: string } };
type Status = { linked: boolean; authorized: boolean; login: string | null };

const errorText = (error: unknown) => error instanceof Error ? error.message : 'GitHub request failed';

export default function LiveGithub({ projects, onConnected }: { projects: { id: string; name: string; provider: string; projectRole: string }[]; onConnected: () => Promise<void> }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [repositoryId, setRepositoryId] = useState<number | ''>('');
  const [projectId, setProjectId] = useState('');
  const [kind, setKind] = useState<'issues' | 'pulls'>('issues');
  const [items, setItems] = useState<Item[]>([]);
  const [selected, setSelected] = useState<Item | null>(null);
  const [comments, setComments] = useState<Comment[]>([]);
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [head, setHead] = useState('');
  const [base, setBase] = useState('main');
  const [comment, setComment] = useState('');
  const [review, setReview] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function loadRepositories() {
    const nextStatus = await api<Status>('/github/status');
    setStatus(nextStatus);
    if (!nextStatus.authorized) return;
    const rows = await api<Repository[]>('/github/repositories');
    setRepositories(rows);
    setRepositoryId(current => rows.some(row => row.id === current) ? current : rows[0]?.id ?? '');
  }

  useEffect(() => { loadRepositories().catch(error => setError(errorText(error))); }, []);
  useEffect(() => {
    setSelected(null); setComments([]); setItems([]);
    if (!repositoryId) return;
    api<Item[]>(`/github/repositories/${repositoryId}/${kind}`)
      .then(rows => setItems(kind === 'issues' ? rows.filter(row => !row.pull_request) : rows))
      .catch(error => setError(errorText(error)));
  }, [repositoryId, kind]);

  async function run(action: () => Promise<unknown>, success: string) {
    setBusy(true); setError(''); setNotice('');
    try {
      await action();
      setNotice(success);
      if (repositoryId) {
        const rows = await api<Item[]>(`/github/repositories/${repositoryId}/${kind}`);
        setItems(kind === 'issues' ? rows.filter(row => !row.pull_request) : rows);
      }
      if (selected) await showComments(selected);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function showComments(item: Item) {
    if (!repositoryId) return;
    setSelected(item);
    try { setComments(await api<Comment[]>(`/github/repositories/${repositoryId}/issues/${item.number}/comments`)); }
    catch (error) { setError(errorText(error)); }
  }

  const path = repositoryId ? `/github/repositories/${repositoryId}` : '';
  return <Stack spacing={2}>
    {error && <Alert severity="error">{error}</Alert>}{notice && <Alert severity="success">{notice}</Alert>}
    {!status?.authorized && <Card><CardContent><Stack spacing={1}>
      <Typography variant="h6">Connect your GitHub account</Typography>
      <Typography variant="body2">Authorize the GitHub App to see repositories where it is installed and act with your GitHub permissions.</Typography>
      <Box><Button variant="contained" href="/api/v1/auth/github/start?intent=link">Connect GitHub</Button></Box>
    </Stack></CardContent></Card>}
    {status?.authorized && <>
      <Card><CardContent><Stack spacing={2}>
        <Typography variant="body2">Connected as <strong>{status.login}</strong>. Repositories appear here when the GitHub App is installed and you have access.</Typography>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
          <TextField select label="Repository" value={repositoryId} onChange={event => setRepositoryId(Number(event.target.value))} sx={{ minWidth: 300 }}>
            {repositories.map(repo => <MenuItem key={repo.id} value={repo.id}>{repo.fullName}</MenuItem>)}
          </TextField>
          <TextField select label="View" value={kind} onChange={event => setKind(event.target.value as 'issues' | 'pulls')} sx={{ minWidth: 160 }}>
            <MenuItem value="issues">Issues</MenuItem><MenuItem value="pulls">Pull requests</MenuItem>
          </TextField>
          <Button onClick={() => loadRepositories().catch(error => setError(errorText(error)))}>Refresh repositories</Button>
          <Button color="inherit" disabled={busy} onClick={async () => {
            setBusy(true); setError('');
            try {
              await api('/github/authorization', { method: 'DELETE' });
              setStatus({ linked: true, authorized: false, login: status.login });
              setRepositories([]); setRepositoryId(''); setItems([]);
              setNotice('GitHub authorization removed from AcuityFlow.');
            } catch (error) { setError(errorText(error)); }
            finally { setBusy(false); }
          }}>Disconnect</Button>
        </Stack>
        {repositories.length === 0 && <Alert severity="info">No accessible installations found. Install the AcuityFlow GitHub App on a repository, or ask the organization owner to approve it.</Alert>}
      </Stack></CardContent></Card>
      {repositoryId && <Card><CardContent><Stack spacing={1.5}>
        <Typography variant="h6">Connect repository to an AcuityFlow project</Typography>
        <TextField select label="GitHub project" value={projectId} onChange={event => setProjectId(event.target.value)} sx={{ maxWidth: 400 }}>
          <MenuItem value="">Select project</MenuItem>
          {projects.filter(row => row.provider.toUpperCase() === 'GITHUB' && row.projectRole === 'MANAGER').map(row => <MenuItem key={row.id} value={row.id}>{row.name}</MenuItem>)}
        </TextField>
        <Box><Button disabled={busy || !projectId} onClick={() => run(async () => {
          const repo = repositories.find(row => row.id === repositoryId);
          if (!repo) return;
          const [owner, name] = repo.fullName.split('/', 2);
          await api('/integrations/github', { method: 'POST', body: JSON.stringify({ project_id: projectId, owner, repo: name, enable_writes: true }) });
          await onConnected();
        }, 'Repository connected to project.')}>Connect selected repository</Button></Box>
      </Stack></CardContent></Card>}
      {repositoryId && <Card><CardContent><Stack spacing={1.5}>
        <Typography variant="h6">Create {kind === 'issues' ? 'issue' : 'pull request'}</Typography>
        <TextField label="Title" value={title} onChange={event => setTitle(event.target.value)} inputProps={{ maxLength: 300 }} />
        <TextField label="Description" value={body} onChange={event => setBody(event.target.value)} multiline minRows={3} inputProps={{ maxLength: 10000 }} />
        {kind === 'pulls' && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
          <TextField label="Head branch" value={head} onChange={event => setHead(event.target.value)} helperText="Branch with your changes" fullWidth />
          <TextField label="Base branch" value={base} onChange={event => setBase(event.target.value)} fullWidth />
        </Stack>}
        <Box><Button variant="contained" disabled={busy || !title.trim() || (kind === 'pulls' && (!head.trim() || !base.trim()))} onClick={() => run(async () => {
          await api(`${path}/${kind}`, { method: 'POST', body: JSON.stringify(kind === 'issues' ? { title: title.trim(), body } : { title: title.trim(), body, head: head.trim(), base: base.trim() }) });
          setTitle(''); setBody(''); setHead('');
        }, `${kind === 'issues' ? 'Issue' : 'Pull request'} created on GitHub.`)}>Create on GitHub</Button></Box>
      </Stack></CardContent></Card>}
      {repositoryId && <Card><CardContent><Stack spacing={1.5}>
        <Typography variant="h6">{kind === 'issues' ? 'Issues' : 'Pull requests'}</Typography>
        {items.map(item => <Stack key={item.number} direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems="center">
          <Button onClick={() => showComments(item)} sx={{ textAlign: 'left' }}>#{item.number} {item.title}</Button>
          <Typography variant="caption">{item.state}</Typography>
          <Button size="small" href={item.html_url} target="_blank" rel="noopener noreferrer">GitHub</Button>
          <Button size="small" disabled={busy} onClick={() => run(() => api(`${path}/${kind}/${item.number}`, { method: 'PATCH', body: JSON.stringify({ state: item.state === 'open' ? 'closed' : 'open' }) }), item.state === 'open' ? 'Closed on GitHub.' : 'Reopened on GitHub.')}>{item.state === 'open' ? 'Close' : 'Reopen'}</Button>
        </Stack>)}
        {items.length === 0 && <Typography color="text.secondary">No items found in this repository.</Typography>}
      </Stack></CardContent></Card>}
      {selected && repositoryId && <Card><CardContent><Stack spacing={1.5}>
        <Typography variant="h6">#{selected.number} {selected.title}</Typography>
        {comments.map(row => <Typography key={row.id} variant="body2"><strong>{row.user?.login || 'GitHub user'}:</strong> {row.body}</Typography>)}
        <TextField label="Comment" value={comment} onChange={event => setComment(event.target.value)} multiline minRows={2} />
        <Box><Button disabled={busy || !comment.trim()} onClick={() => run(async () => {
          await api(`${path}/issues/${selected.number}/comments`, { method: 'POST', body: JSON.stringify({ body: comment.trim() }) }); setComment('');
        }, 'Comment posted on GitHub.')}>Post comment</Button></Box>
        {kind === 'pulls' && <>
          <TextField label="Review note" value={review} onChange={event => setReview(event.target.value)} multiline minRows={2} />
          <Stack direction="row" spacing={1}>{(['APPROVE', 'REQUEST_CHANGES', 'COMMENT'] as const).map(event => <Button key={event} disabled={busy || (event !== 'APPROVE' && !review.trim())} onClick={() => run(async () => {
            await api(`${path}/pulls/${selected.number}/reviews`, { method: 'POST', body: JSON.stringify({ event, body: review.trim() }) }); setReview('');
          }, 'Review submitted on GitHub.')}>{event.replace('_', ' ')}</Button>)}</Stack>
        </>}
      </Stack></CardContent></Card>}
    </>}
  </Stack>;
}
