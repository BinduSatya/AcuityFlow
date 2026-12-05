import { Alert, Box, Button, IconButton, MenuItem, Stack, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography } from '@mui/material';
import DashboardOutlinedIcon from '@mui/icons-material/DashboardOutlined';
import ViewKanbanOutlinedIcon from '@mui/icons-material/ViewKanbanOutlined';
import TimelineOutlinedIcon from '@mui/icons-material/TimelineOutlined';
import RateReviewOutlinedIcon from '@mui/icons-material/RateReviewOutlined';
import EventAvailableOutlinedIcon from '@mui/icons-material/EventAvailableOutlined';
import GroupsOutlinedIcon from '@mui/icons-material/GroupsOutlined';
import NotificationsNoneOutlinedIcon from '@mui/icons-material/NotificationsNoneOutlined';
import SyncOutlinedIcon from '@mui/icons-material/SyncOutlined';
import AccountTreeOutlinedIcon from '@mui/icons-material/AccountTreeOutlined';
import MenuIcon from '@mui/icons-material/Menu';
import DarkModeOutlinedIcon from '@mui/icons-material/DarkModeOutlined';
import LightModeOutlinedIcon from '@mui/icons-material/LightModeOutlined';
import { useQueryClient } from '@tanstack/react-query';
import { lazy, Suspense, useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ApiError, write } from '../api/client';
import { type Actor, type Membership, type Project, type WorkItem, can, Feedback, useList, useRecord } from './native';
import { Overview, WorkItems, type WorkItemsMode, workItemsUrl } from './NativeWork';
import { NativeEntries, NativeEvidence } from './NativeEntries';
import { ActionCenter, MyWork } from './NativeDaily';

const NativeSprints = lazy(() => import('./NativeSprints'));
const NativePeople = lazy(() => import('./NativePeople'));
const NativeReviews = lazy(() => import('./NativeReviews'));
const NativeGitHub = lazy(() => import('./NativeGitHub'));
const NativeRepositories = lazy(() => import('./NativeRepositories'));

function SignIn({ onSignedIn }: { onSignedIn: (actor: Actor) => void }) {
  const location = useLocation();
  const [mode, setMode] = useState(() => {
    if (location.pathname === '/invitation') return 'invite';
    if (location.pathname === '/password-reset') return 'reset';
    return 'login';
  });
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [token, setToken] = useState('');
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  function choose(next: string) {
    setMode(next);
    setError('');
    setToken('');
    setPassword('');
  }

  async function submit() {
    setWorking(true);
    setError('');
    setNotice('');
    try {
      if (mode === 'login') {
        onSignedIn(await write<Actor>('/auth/login', 'POST', { email, password }));
      } else {
        await write(mode === 'invite' ? '/invitations/accept' : '/auth/password-reset', 'POST', { token: token.trim(), password });
        setNotice(mode === 'invite' ? 'Invitation accepted. Sign in with your new password.' : 'Password updated. Sign in with your new password.');
        choose('login');
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Sign-in request failed');
    } finally {
      setWorking(false);
    }
  }

  return <main className="login-shell">
    <aside className="login-aside">
      <Stack direction="row" spacing={1.5} alignItems="center"><span className="brand-mark" aria-hidden="true">A</span><Typography variant="h6">AcuityFlow</Typography></Stack>
      <Typography className="login-description" variant="h4">Work, delivery, and reviews in one workspace.</Typography>
    </aside>
    <div className="login-content"><Stack className="login-form" spacing={2.5} component="form" onSubmit={event => { event.preventDefault(); void submit(); }}>
      <Typography variant="h4" component="h1">{mode === 'login' ? 'Sign in' : mode === 'invite' ? 'Accept invitation' : 'Reset password'}</Typography>
      {error && <Alert severity="error">{error}</Alert>}
      {notice && <Alert severity="success">{notice}</Alert>}
      {mode === 'login' ? <TextField type="email" label="Email" autoComplete="username" value={email} onChange={event => setEmail(event.target.value)} required />
        : <TextField label={mode === 'invite' ? 'Invitation token' : 'Reset token'} value={token} onChange={event => setToken(event.target.value)} required />}
      <TextField type="password" label={mode === 'login' ? 'Password' : 'New password'} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} slotProps={{ htmlInput: { minLength: mode === 'login' ? 1 : 12 } }} value={password} onChange={event => setPassword(event.target.value)} required />
      <Button variant="contained" type="submit" disabled={working}>{mode === 'login' ? 'Sign in' : mode === 'invite' ? 'Accept invitation' : 'Save password'}</Button>
      {mode === 'login' && <Button href="/api/v2/auth/github/start?intent=login" variant="outlined">Sign in with GitHub</Button>}
      <Stack direction="row" flexWrap="wrap" gap={1}>
        {mode !== 'login' && <Button size="small" onClick={() => choose('login')}>Back to sign in</Button>}
        {mode !== 'invite' && <Button size="small" onClick={() => choose('invite')}>Accept invitation</Button>}
        {mode !== 'reset' && <Button size="small" onClick={() => choose('reset')}>Use reset token</Button>}
      </Stack>
    </Stack></div>
  </main>;
}

const navigation = [
  { id: 'overview', label: 'Overview', icon: DashboardOutlinedIcon, permission: 'work.read' },
  { id: 'my-work', label: 'My Work', icon: EventAvailableOutlinedIcon, permission: 'work.read' },
  { id: 'actions', label: 'Action Center', icon: NotificationsNoneOutlinedIcon, permission: 'work.read' },
  { id: 'repositories', label: 'Repositories', icon: AccountTreeOutlinedIcon, permission: 'work.read' },
  { id: 'sprints', label: 'Sprints', icon: TimelineOutlinedIcon, permission: 'work.read' },
  { id: 'work-items', label: 'Work Items', icon: ViewKanbanOutlinedIcon, permission: 'work.read' },
  { id: 'work-entries', label: 'Work Entries', icon: EventAvailableOutlinedIcon, permission: 'work.read' },
  { id: 'reviews', label: 'Reviews', icon: RateReviewOutlinedIcon, permission: 'review.read' },
  { id: 'history', label: 'Evidence', icon: TimelineOutlinedIcon, permission: 'ai.read' },
  { id: 'directory', label: 'People & Projects', icon: GroupsOutlinedIcon, permission: 'project.manage' },
  { id: 'github', label: 'GitHub', icon: SyncOutlinedIcon, permission: 'work.read' },
];

function Workspace({ actor, logout }: { actor: Actor; logout: () => Promise<void> }) {
  const [selectedProject, setSelectedProject] = useState('');
  const [logoutError, setLogoutError] = useState('');
  const [menuOpen, setMenuOpen] = useState(false);
  const [colorMode, setColorMode] = useState<'light' | 'dark'>(() => document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light');
  const location = useLocation();
  const navigate = useNavigate();
  const [requestedView, workItemId] = location.pathname.split('/').slice(1);
  const aliases: Record<string, string> = { admin: 'directory', leave: 'work-entries', daily: 'my-work', retros: 'sprints', projects: 'overview', work: 'work-entries', board: 'work-items', tickets: 'work-items', notifications: 'actions' };
  const view = aliases[requestedView] || requestedView;
  const workItemsMode = requestedView === 'tickets' || new URLSearchParams(location.search).get('view') === 'list' ? 'list' : 'board';
  const menu = navigation.filter(item => can(actor, item.permission));
  const currentView = view ? menu.find(item => item.id === view) : menu[0];
  const projects = useList<Project>('/projects', can(actor, 'work.read'));
  const linkedItem = useRecord<WorkItem>(`/work-items/${workItemId}`, !!workItemId && currentView?.id === 'work-items');
  const project = projects.data?.find(row => row.id === (linkedItem.data?.project_id || selectedProject)) || projects.data?.[0];
  const members = useList<Membership>(`/projects/${project?.id}/memberships`, !!project);
  const manages = !!project && can(actor, 'project.manage') && (actor.roles.includes('ADMIN') ||
    (actor.roles.includes('MANAGER') && members.data?.some(member => member.user_id === actor.userId && member.role === 'manager') === true));

  async function signOut() {
    try { await logout(); }
    catch (error) { setLogoutError(error instanceof Error ? error.message : 'Could not sign out'); }
  }

  function toggleMode() {
    const next = colorMode === 'dark' ? 'light' : 'dark';
    localStorage.setItem('acuity-color-mode', next);
    document.documentElement.dataset.theme = next;
    setColorMode(next);
    window.dispatchEvent(new CustomEvent('acuity-color-mode', { detail: next }));
  }

  let page;
  switch (currentView?.id) {
    case 'reviews': page = <NativeReviews actor={actor} />; break;
    case 'history': page = <NativeEvidence project={project} />; break;
    case 'actions': page = <ActionCenter actor={actor} project={project} manages={manages} />; break;
    case 'my-work': page = <MyWork actor={actor} project={project} />; break;
    case 'repositories': page = <NativeRepositories actor={actor} projects={projects.data || []} repositoryKey={workItemId} />; break;
    case 'directory': page = <NativePeople actor={actor} project={project} members={members.data || []} manages={manages} />; break;
    case 'github': page = <NativeGitHub actor={actor} project={project} />; break;
    case 'work-entries': page = <NativeEntries actor={actor} project={project} members={members.data || []} manages={manages} />; break;
    case 'overview': if (project) page = <Overview key={project.id} project={project} actor={actor} />; break;
    case 'work-items':
      if (project) page = <WorkItems key={project.id} actor={actor} project={project} manages={manages} members={members.data || []} mode={workItemsMode} itemId={workItemId} />;
      break;
    case 'sprints': if (project) page = <NativeSprints key={project.id} actor={actor} project={project} manages={manages} />; break;
  }

  return <div className="app-shell">
    <aside className={`app-sidebar ${menuOpen ? 'open' : ''}`}>
      <div className="app-brand"><span className="brand-mark" aria-hidden="true">A</span><span className="brand-name">AcuityFlow</span></div>
      <nav aria-label="Workspace">{menu.map(item => <button key={item.id} className={`nav-item ${item.id === currentView?.id ? 'active' : ''}`} aria-current={item.id === currentView?.id ? 'page' : undefined} onClick={() => { navigate(`/${item.id}`); setMenuOpen(false); }}><item.icon />{item.label}</button>)}</nav>
      <div className="sidebar-footer"><Typography variant="subtitle2">{actor.name}</Typography><Typography variant="body2" color="text.secondary">{actor.roles.join(', ')}</Typography></div>
    </aside>
    <main className="workspace-main">
      <header className="workspace-topbar">
        <IconButton className="mobile-menu-button" aria-label="Open navigation" aria-expanded={menuOpen} onClick={() => setMenuOpen(open => !open)}><MenuIcon /></IconButton>
        {view === 'repositories' ? <Typography variant="subtitle2">All permitted repositories</Typography> : project ? <TextField select size="small" label="Project" value={project.id} onChange={event => { setSelectedProject(event.target.value); if (workItemId) navigate(view === 'work-items' ? workItemsUrl(workItemsMode) : `/${currentView?.id}`); }} sx={{ minWidth: 200 }}>
          {projects.data?.map(row => <MenuItem key={row.id} value={row.id}>{row.name}</MenuItem>)}
        </TextField> : <Typography variant="subtitle2">Workspace</Typography>}
        <Stack direction="row" alignItems="center" spacing={1}>
          <Tooltip title={colorMode === 'dark' ? 'Use light theme' : 'Use dark theme'}><IconButton aria-label={colorMode === 'dark' ? 'Use light theme' : 'Use dark theme'} onClick={toggleMode}>{colorMode === 'dark' ? <LightModeOutlinedIcon /> : <DarkModeOutlinedIcon />}</IconButton></Tooltip>
          <Button onClick={signOut}>Sign out</Button>
        </Stack>
      </header>
      <div className="workspace-content">
        <div className="page-heading">
          <Typography component="h1" variant="h4">{currentView?.label || 'Workspace'}</Typography>
          {currentView?.id === 'work-items' && project && !workItemId && <ToggleButtonGroup
            aria-label="Work items view" size="small" exclusive value={workItemsMode}
            onChange={(_, mode: WorkItemsMode | null) => { if (mode) navigate(workItemsUrl(mode)); }}>
            <ToggleButton value="board">Kanban</ToggleButton>
            <ToggleButton value="list">List</ToggleButton>
          </ToggleButtonGroup>}
        </div>
        {logoutError && <Alert severity="error">{logoutError}</Alert>}
        {projects.error && <Alert severity="error">{projects.error.message}</Alert>}
        {members.error && <Alert severity="error">{members.error.message}</Alert>}
        <Suspense fallback={<Feedback loading />}>{page || <Feedback loading={!!currentView && can(actor, 'work.read') && projects.isPending && !projects.isError}>
          <Alert severity={view && !currentView ? 'warning' : 'info'}>{view && !currentView ? 'You do not have access to this page.' : currentView ? 'No projects are available to your account.' : 'Your account has no workspace permissions.'}</Alert>
        </Feedback>}</Suspense>
      </div>
    </main>
  </div>;
}

export default function LiveWorkspace() {
  const queries = useQueryClient();
  const session = useRecord<Actor | null>('/me');
  const navigate = useNavigate();
  useEffect(() => {
    function clearSession() {
      queries.setQueryData(['/me'], null);
      queries.removeQueries({ predicate: query => query.queryKey[0] !== '/me' });
    }
    window.addEventListener('acuity-session-expired', clearSession);
    return () => window.removeEventListener('acuity-session-expired', clearSession);
  }, [queries]);

  if (session.isPending) return <Box component="main" sx={{ p: 4 }}><Feedback loading /></Box>;
  if (session.error && (!(session.error instanceof ApiError) || session.error.status !== 401)) {
    return <Stack component="main" sx={{ maxWidth: 560, m: 'auto', p: 4 }} spacing={2}><Alert severity="error">{session.error.message}</Alert><Button onClick={() => session.refetch()}>Try again</Button></Stack>;
  }
  if (!session.data) return <SignIn onSignedIn={actor => { queries.removeQueries({ predicate: query => query.queryKey[0] !== '/me' }); queries.setQueryData(['/me'], actor); if (location.hash.includes('invitation') || location.hash.includes('password-reset')) navigate('/overview'); }} />;
  return <Workspace actor={session.data} logout={async () => { await write('/auth/logout', 'POST'); queries.setQueryData(['/me'], null); queries.removeQueries({ predicate: query => query.queryKey[0] !== '/me' }); navigate('/overview'); }} />;
}
