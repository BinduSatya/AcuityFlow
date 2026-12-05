import { useEffect, useRef, useState } from 'react';
import { Alert, Button, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { api, write } from '../api/client';
import { Panel } from './native';
import GitHubRepositoryWork, { repositoryWorkPath, type WorkKind } from './GitHubRepositoryWork';
import type { GitHubAccountRepository, GitHubAccountStatus } from './repositoryModel';

type Item = { number: number; title: string; state: string; html_url: string; pull_request?: unknown; assignees?: { login: string }[] };
type Comment = { id: number; body: string; user?: { login: string } };
type GitHubReview = { id: number; state: string; body?: string; user?: { login: string } };
type PersonalItem = { id: number; number: number; title: string; url: string; state: string; repository: string };
type PersonalPage = { items: PersonalItem[]; hasMore: boolean; incomplete: boolean };
type SyncReceipt = { run_id?: string; state: string; queued?: boolean; error?: string };
type GitHubProject = { id: string; title: string; owner: string | null };
type GitHubProjectItem = { id: string; title: string; kind: string | null };
const personalWorkPath = '/github/my-work';
const message = (error: unknown) => error instanceof Error ? error.message : 'GitHub request failed';
const authNotices: Record<string, string> = {
  linked: 'GitHub connected.',
  signed_in: 'Signed in with GitHub.',
  installed: 'GitHub repository access updated.',
  install_requested: 'Installation requested. A GitHub organization owner must approve it before its repositories appear.',
};

function PersonalWork({ kind, login }: { kind: WorkKind; login: string | null }) {
  const label = kind === 'issues' ? 'issues' : 'pull requests';
  const work = useInfiniteQuery({
    queryKey: [personalWorkPath, login, kind],
    queryFn: ({ pageParam, signal }) => api<PersonalPage>(`${personalWorkPath}/${kind}?page=${pageParam}`, { signal }),
    initialPageParam: 1,
    getNextPageParam: (last, _pages, page) => last.hasMore ? page + 1 : undefined,
    gcTime: 0,
  });
  const items = new Map(work.data?.pages.flatMap(page => page.items).map(item => [item.id, item]));

  return <Panel title={`My ${label}`}>
    {work.isPending && <Typography role="status">Syncing {label}…</Typography>}
    {work.isError && <Alert severity="error">{message(work.error)}</Alert>}
    {work.isSuccess && <>
      {work.data.pages.some(page => page.incomplete) && <Alert severity="info">GitHub returned partial search results.</Alert>}
      {[...items.values()].map(item => <Stack key={item.id} direction="row" gap={1} alignItems="center" flexWrap="wrap">
        <Button href={item.url} target="_blank" rel="noopener noreferrer">#{item.number} {item.title}</Button>
        <Typography variant="body2" color="text.secondary">{item.repository} · {item.state}</Typography>
      </Stack>)}
      {!items.size && !work.hasNextPage && <Typography>No {label} authored by or assigned to you.</Typography>}
    </>}
    {work.hasNextPage && <Button disabled={work.isFetching} onClick={() => void work.fetchNextPage()}>
      {work.isFetchingNextPage ? 'Loading…' : 'Load more'}
    </Button>}
    <Button sx={{ alignSelf: 'flex-start' }} disabled={work.isFetching} onClick={() => void work.refetch()}>Refresh {label}</Button>
  </Panel>;
}

export default function NativeGitHubAccount() {
  const queries = useQueryClient();
  const browser = useRef<HTMLDivElement>(null);
  const [searchParams] = useSearchParams();
  const requestedRepository = searchParams.get('repository');
  const [status, setStatus] = useState<GitHubAccountStatus>();
  const [repos, setRepos] = useState<GitHubAccountRepository[]>([]);
  const [repoId, setRepoId] = useState<number | ''>('');
  const [kind, setKind] = useState<WorkKind>('issues');
  const [selected, setSelected] = useState<Item>();
  const [comments, setComments] = useState<Comment[]>([]);
  const [reviews, setReviews] = useState<GitHubReview[]>([]);
  const [reviewComments, setReviewComments] = useState<Comment[]>([]);
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [head, setHead] = useState('');
  const [base, setBase] = useState('main');
  const [assignees, setAssignees] = useState('');
  const [reviewers, setReviewers] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [syncRun, setSyncRun] = useState<SyncReceipt>();
  const [selectedProject, setSelectedProject] = useState<string>('');
  const path = repoId ? `/github/repositories/${repoId}` : '';
  const projects = useQuery({
    queryKey: ['/github/projects'],
    queryFn: () => api<GitHubProject[]>('/github/projects'),
    enabled: !!status?.authorized,
  });
  const projectItems = useInfiniteQuery({
    queryKey: ['/github/projects', selectedProject, 'items'],
    queryFn: ({ pageParam }) => api<GitHubProjectItem[]>(`/github/projects/${encodeURIComponent(selectedProject)}/items?page=${pageParam}`),
    enabled: !!status?.authorized && !!selectedProject,
    initialPageParam: 1,
    getNextPageParam: (last, _pages, page) => last.length === 100 ? page + 1 : undefined,
  });
  const repositoryItems = useInfiniteQuery({
    queryKey: [path, status?.login, kind],
    queryFn: ({ pageParam, signal }) => api<Item[]>(`${path}/${kind}?page=${pageParam}`, { signal }),
    enabled: !!path && !!status?.authorized,
    initialPageParam: 1,
    getNextPageParam: (last, _pages, page) => last.length === 100 ? page + 1 : undefined,
    gcTime: 0,
  });
  const items = [...new Map((repositoryItems.data?.pages.flat() ?? [])
    .filter(item => kind === 'pulls' || !item.pull_request)
    .map(item => [item.number, item] as const)).values()];
  const names = (value: string) => value.split(',').map(name => name.trim()).filter(Boolean);

  async function refreshAccount() {
    const next = await api<GitHubAccountStatus>('/github/status');
    setStatus(next);
    queries.setQueryData(['/github/status'], next);
    if (next.authorized) {
      const found = await api<GitHubAccountRepository[]>('/github/repositories');
      setRepos(found);
      queries.setQueryData(['/github/repositories'], found);
      setRepoId(current => found.some(repo => repo.id === current) ? current
        : found.find(repo => String(repo.id) === requestedRepository)?.id ?? found[0]?.id ?? '');
    } else {
      setRepos([]); setRepoId('');
      queries.removeQueries({ queryKey: ['/github/repositories'] });
    }
  }

  useEffect(() => { void refreshAccount().catch(failure => setError(message(failure))); }, []);
  useEffect(() => {
    setSelected(undefined); setComments([]); setReviews([]); setReviewComments([]);
  }, [repoId, kind]);
  useEffect(() => {
    if (!syncRun?.run_id || !['pending', 'running'].includes(syncRun.state)) return;
    const timer = window.setInterval(() => {
      void api<SyncReceipt>(`/github/sync/${syncRun.run_id}`).then(result => {
        setSyncRun(result);
        if (result.state === 'succeeded') {
          void refreshAccount();
          void queries.invalidateQueries({ queryKey: [personalWorkPath] });
          void queries.invalidateQueries({ queryKey: [repositoryWorkPath] });
          void repositoryItems.refetch();
          void queries.invalidateQueries({ queryKey: ['/github/projects'] });
        }
      }).catch(failure => setError(message(failure)));
    }, 2500);
    return () => window.clearInterval(timer);
  }, [syncRun?.run_id, syncRun?.state]);

  async function queueRefresh(scope: string, label: string) {
    setBusy(true); setError(''); setNotice('');
    try {
      const receipt = await write<SyncReceipt>(scope, 'POST', {});
      setSyncRun(receipt);
      setNotice(`${label} sync ${receipt.queued ? 'queued' : 'already running'}.`);
    } catch (failure) { setError(message(failure)); }
    finally { setBusy(false); }
  }

  async function run(action: () => Promise<unknown>, success: string, refreshRepository = true) {
    setBusy(true); setError(''); setNotice('');
    try {
      await action();
      setNotice(success);
      if (refreshRepository) {
        void queries.invalidateQueries({ queryKey: [personalWorkPath] });
        void queries.invalidateQueries({ queryKey: [repositoryWorkPath] });
        await repositoryItems.refetch();
      }
    }
    catch (failure) { setError(message(failure)); }
    finally { setBusy(false); }
  }

  async function show(item: Item) {
    setSelected(item);
    try {
      const [conversation, pullReviews, codeComments] = await Promise.all([
        api<Comment[]>(`${path}/issues/${item.number}/comments`),
        kind === 'pulls' ? api<GitHubReview[]>(`${path}/pulls/${item.number}/reviews`) : Promise.resolve([]),
        kind === 'pulls' ? api<Comment[]>(`${path}/pulls/${item.number}/review-comments`) : Promise.resolve([]),
      ]);
      setComments(conversation); setReviews(pullReviews); setReviewComments(codeComments);
    }
    catch (failure) { setError(message(failure)); }
  }

  const auth = new URLSearchParams(window.location.search);
  const authNotice = authNotices[auth.get('github_auth') ?? ''];
  const installButton = (label: string, variant: 'text' | 'contained' = 'text') => status?.installUrl
    ? <Button href={status.installUrl} variant={variant} sx={{ alignSelf: 'flex-start' }}>{label}</Button>
    : null;
  return <Stack spacing={2}>
    {auth.get('github_auth') === 'error' && <Alert severity="error">{auth.get('message') || 'GitHub connection failed'}</Alert>}
    {authNotice && <Alert severity="info">{authNotice}</Alert>}
    {error && <Alert severity="error">{error}</Alert>}
    {notice && <Alert severity="success">{notice}</Alert>}
    {syncRun?.run_id && <Alert severity={syncRun.state === 'dead' ? 'error' : 'info'}>
      GitHub data sync: {syncRun.state}{syncRun.error ? ` (${syncRun.error})` : ''}
    </Alert>}
    <Panel title="Your GitHub account">
      {status?.authorized ? <Stack spacing={1}>
        <Typography>Connected as {status.login}. Repositories appear when both you and the GitHub App have access.</Typography>
        <Stack direction="row" gap={1} flexWrap="wrap">
          <Button disabled={busy} onClick={() => void queueRefresh('/github/sync', 'All GitHub data')}>Sync all data</Button>
          <Button disabled={busy} onClick={() => void queueRefresh('/github/projects/sync', 'GitHub Projects')}>Sync projects</Button>
          <Button onClick={() => void refreshAccount()
            .then(() => Promise.all([
              queries.invalidateQueries({ queryKey: [personalWorkPath] }),
              queries.invalidateQueries({ queryKey: [repositoryWorkPath] }),
            ]))
            .catch(failure => setError(message(failure)))}>Refresh repositories</Button>
          {installButton('Manage repository access')}
          <Button disabled={busy} onClick={() => void run(async () => {
            await api('/github/authorization', { method: 'DELETE' });
            setStatus(undefined);
            setRepos([]); setRepoId('');
            await refreshAccount();
          }, 'GitHub disconnected', false)}>Disconnect</Button>
        </Stack>
      </Stack> : <Stack spacing={1}>
        <Typography>Connect your GitHub account to browse and work on repositories you can access.</Typography>
        {status?.connectionError
          ? <Alert severity="info">GitHub connection is unavailable in this environment. {status.connectionError}.</Alert>
          : status && <Button href="/api/v2/auth/github/start?intent=link" variant="contained" sx={{ alignSelf: 'flex-start' }}>Connect GitHub</Button>}
      </Stack>}
    </Panel>
    {status?.authorized && <Panel title="GitHub Projects">
      <Stack spacing={1}>
        {projects.isError && <Alert severity="error">{message(projects.error)}</Alert>}
        {projects.data?.map(project => <Stack key={project.id} direction="row" gap={1} alignItems="center" flexWrap="wrap">
          <Button onClick={() => setSelectedProject(project.id)}>{project.title}</Button>
          <Typography variant="body2" color="text.secondary">{project.owner}</Typography>
          <Button disabled={busy} onClick={() => void queueRefresh(`/github/projects/${encodeURIComponent(project.id)}/sync`, `Project ${project.title}`)}>Sync project</Button>
        </Stack>)}
        {projects.isSuccess && !projects.data.length && <Typography>No synced projects yet.</Typography>}
        {selectedProject && <>
          {projectItems.isError && <Alert severity="error">{message(projectItems.error)}</Alert>}
          {projectItems.data?.pages.flat().map(item => <Stack key={item.id} direction="row" gap={1} alignItems="center" flexWrap="wrap">
            <Typography variant="body2">{item.title}</Typography>
            <Button disabled={busy} onClick={() => void queueRefresh(`/github/projects/${encodeURIComponent(selectedProject)}/items/${encodeURIComponent(item.id)}/sync`, `Project item ${item.title}`)}>Sync item</Button>
          </Stack>)}
          {projectItems.hasNextPage && <Button disabled={projectItems.isFetching} onClick={() => void projectItems.fetchNextPage()}>Load more project items</Button>}
        </>}
      </Stack>
    </Panel>}
    {status?.authorized && <>
      {!repos.length && <Alert severity="info" action={installButton('Install on GitHub', 'contained')}>
        No accessible repositories yet. Install the AcuityFlow GitHub App and choose which repositories it can use. For an organization, an owner may need to approve it.
      </Alert>}
      {!!repos.length && <>
        <GitHubRepositoryWork login={status.login} repositoryIds={repos.map(repo => repo.id)} onBrowse={(id, kind) => {
          setRepoId(id);
          setKind(kind);
          browser.current?.scrollIntoView({ block: 'start' });
        }} />
        <PersonalWork kind="issues" login={status.login} />
        <PersonalWork kind="pulls" login={status.login} />
      </>}
      {!!repos.length && <div ref={browser}><Panel title="GitHub repositories">
        <Stack direction={{ xs: 'column', sm: 'row' }} gap={1}>
          <TextField select label="Repository" size="small" value={repoId} onChange={event => setRepoId(Number(event.target.value))} sx={{ minWidth: 250 }}>
            {repos.map(repo => <MenuItem key={repo.id} value={repo.id}>{repo.fullName}</MenuItem>)}
          </TextField>
          <TextField select label="View" size="small" value={kind} onChange={event => setKind(event.target.value as WorkKind)} sx={{ minWidth: 160 }}>
            <MenuItem value="issues">Issues</MenuItem><MenuItem value="pulls">Pull requests</MenuItem>
          </TextField>
          <Button disabled={repositoryItems.isFetching} onClick={() => void repositoryItems.refetch()}>Refresh</Button>
          <Button disabled={busy} onClick={() => void queueRefresh(`/github/repositories/${repoId}/sync`, 'Repository')}>Sync repository data</Button>
          <Button disabled={busy} onClick={() => void queueRefresh(`/github/repositories/${repoId}/sync?data_type=${kind}`, kind === 'issues' ? 'Issues' : 'Pull requests')}>Sync {kind === 'issues' ? 'issues' : 'pull requests'}</Button>
          <Button disabled={busy} onClick={() => void queueRefresh(`/github/repositories/${repoId}/sync?data_type=comments`, 'Comments')}>Sync comments</Button>
          <Button disabled={busy} onClick={() => void queueRefresh(`/github/repositories/${repoId}/sync?data_type=review_comments`, 'PR review comments')}>Sync PR review comments</Button>
          <Button disabled={busy} onClick={() => void queueRefresh(`/github/repositories/${repoId}/sync?data_type=reviews`, 'Reviews')}>Sync reviews</Button>
        </Stack>
      </Panel></div>}
      {repoId && <Panel title={`Create ${kind === 'issues' ? 'issue' : 'pull request'}`}>
        <Stack spacing={1}>
          <TextField label="Title" value={title} onChange={event => setTitle(event.target.value)} />
          <TextField label="Description" multiline minRows={2} value={body} onChange={event => setBody(event.target.value)} />
          {kind === 'issues' && <TextField label="GitHub assignees (comma separated logins)" value={assignees} onChange={event => setAssignees(event.target.value)} />}
          {kind === 'pulls' && <Stack direction={{ xs: 'column', sm: 'row' }} gap={1}>
            <TextField label="Head branch with changes" value={head} onChange={event => setHead(event.target.value)} />
            <TextField label="Base branch" value={base} onChange={event => setBase(event.target.value)} />
          </Stack>}
          <Button variant="contained" sx={{ alignSelf: 'flex-start' }} disabled={busy || !title.trim() || (kind === 'pulls' && (!head.trim() || !base.trim()))}
            onClick={() => void run(async () => {
              await write(`${path}/${kind}`, 'POST', kind === 'issues'
                ? { title: title.trim(), body, assignees: names(assignees) }
                : { title: title.trim(), body, head: head.trim(), base: base.trim() });
              setTitle(''); setBody(''); setHead(''); setAssignees('');
            }, 'Created on GitHub')}>Create on GitHub</Button>
        </Stack>
      </Panel>}
      {repoId && <Panel title={kind === 'issues' ? 'Issues' : 'Pull requests'}>
        <Stack spacing={1}>
          {repositoryItems.isPending && <Typography role="status">Loading repository work…</Typography>}
          {repositoryItems.isError && <Alert severity="error">{message(repositoryItems.error)}</Alert>}
          {items.map(item => <Stack key={item.number} direction="row" gap={1} alignItems="center" flexWrap="wrap">
          <Button onClick={() => void show(item)}>#{item.number} {item.title}</Button>
          <Typography variant="body2">{item.state}</Typography>
          <Button href={item.html_url} target="_blank" rel="noopener noreferrer">GitHub</Button>
          <Button disabled={busy} onClick={() => void queueRefresh(`${path}/${kind}/${item.number}/sync`, `#${item.number}`)}>Sync item</Button>
          <Button disabled={busy} onClick={() => void run(() => write(`${path}/${kind}/${item.number}`, 'PATCH', { state: item.state === 'open' ? 'closed' : 'open' }), 'Updated on GitHub')}>{item.state === 'open' ? 'Close' : 'Reopen'}</Button>
        </Stack>)}{repositoryItems.isSuccess && !items.length && !repositoryItems.hasNextPage && <Typography>No items found.</Typography>}
          {repositoryItems.hasNextPage && <Button disabled={busy || repositoryItems.isFetching} onClick={() => void repositoryItems.fetchNextPage()}>Load more</Button>}
        </Stack>
      </Panel>}
      {selected && repoId && <Panel title={`#${selected.number} ${selected.title}`}>
        <Stack spacing={1}>
          {comments.map(comment => <Stack key={comment.id} direction="row" alignItems="center" gap={1}>
            <Typography variant="body2">{comment.user?.login || 'GitHub user'}: {comment.body}</Typography>
            <Button size="small" disabled={busy} onClick={() => void queueRefresh(`${path}/comments/comments/${comment.id}/sync`, 'Comment')}>Sync comment</Button>
          </Stack>)}
          {reviews.map(review => <Stack key={review.id} direction="row" alignItems="center" gap={1}>
            <Typography variant="body2">{review.user?.login || 'GitHub user'}: {review.state} {review.body}</Typography>
            <Button size="small" disabled={busy} onClick={() => void queueRefresh(`${path}/pulls/${selected.number}/reviews/${review.id}/sync`, 'Review')}>Sync review</Button>
          </Stack>)}
          {reviewComments.map(comment => <Stack key={comment.id} direction="row" alignItems="center" gap={1}>
            <Typography variant="body2">{comment.user?.login || 'GitHub user'}: {comment.body}</Typography>
            <Button size="small" disabled={busy} onClick={() => void queueRefresh(`${path}/comments/review_comments/${comment.id}/sync`, 'PR review comment')}>Sync PR review comment</Button>
          </Stack>)}
          <TextField label="Comment or review note" multiline value={note} onChange={event => setNote(event.target.value)} />
          <Stack direction="row" gap={1} flexWrap="wrap">
            <Button disabled={busy || !note.trim()} onClick={() => void run(async () => { await write(`${path}/issues/${selected.number}/comments`, 'POST', { body: note.trim() }); setNote(''); await show(selected); }, 'Comment posted')}>Comment</Button>
            {kind === 'pulls' && (['APPROVE', 'REQUEST_CHANGES', 'COMMENT'] as const).map(event =>
              <Button key={event} disabled={busy || (event !== 'APPROVE' && !note.trim())} onClick={() => void run(async () => { await write(`${path}/pulls/${selected.number}/reviews`, 'POST', { event, body: note.trim() }); setNote(''); }, 'Review submitted')}>{event.replace('_', ' ')}</Button>)}
          </Stack>
          {kind === 'pulls' && <Stack direction="row" gap={1}>
            <TextField label="Reviewers (comma separated logins)" size="small" value={reviewers} onChange={event => setReviewers(event.target.value)} />
            <Button disabled={busy || !names(reviewers).length} onClick={() => void run(async () => { await write(`${path}/pulls/${selected.number}/requested_reviewers`, 'POST', { reviewers: names(reviewers) }); setReviewers(''); }, 'Reviewers requested')}>Request review</Button>
          </Stack>}
          <Stack direction="row" gap={1}>
            <TextField label="GitHub assignees (comma separated logins)" size="small" value={assignees} onChange={event => setAssignees(event.target.value)} />
            <Button disabled={busy} onClick={() => void run(() => write(`${path}/issues/${selected.number}`, 'PATCH', { assignees: names(assignees) }), 'Assignees updated')}>Set assignees</Button>
          </Stack>
        </Stack>
      </Panel>}
    </>}
  </Stack>;
}
