import { Alert, Box, Button, Dialog, DialogContent, DialogTitle, Drawer, IconButton, Menu, MenuItem, Stack, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography } from '@mui/material';
import DashboardOutlinedIcon from '@mui/icons-material/DashboardOutlined';
import ViewKanbanOutlinedIcon from '@mui/icons-material/ViewKanbanOutlined';
import TimelineOutlinedIcon from '@mui/icons-material/TimelineOutlined';
import RateReviewOutlinedIcon from '@mui/icons-material/RateReviewOutlined';
import EventAvailableOutlinedIcon from '@mui/icons-material/EventAvailableOutlined';
import GroupsOutlinedIcon from '@mui/icons-material/GroupsOutlined';
import NotificationsNoneOutlinedIcon from '@mui/icons-material/NotificationsNoneOutlined';
import ChatBubbleOutlineRoundedIcon from '@mui/icons-material/ChatBubbleOutlineRounded';
import ExtensionOutlinedIcon from '@mui/icons-material/ExtensionOutlined';
import AccountTreeOutlinedIcon from '@mui/icons-material/AccountTreeOutlined';
import MenuIcon from '@mui/icons-material/Menu';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import { useQueryClient } from '@tanstack/react-query';
import { lazy, Suspense, useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ApiError, write } from '../api/client';
import { type Actor, type Membership, type Project, type WorkItem, Avatar, can, Feedback, useList, useRecord } from './native';
import FactCheckOutlinedIcon from '@mui/icons-material/FactCheckOutlined';
import WorkHistoryOutlinedIcon from '@mui/icons-material/WorkHistoryOutlined';
import LogoutRoundedIcon from '@mui/icons-material/LogoutRounded';
import ChevronRightRoundedIcon from '@mui/icons-material/ChevronRightRounded';
import { Overview, WorkItems, type WorkItemsMode, workItemsUrl } from './NativeWork';
import { NativeEntries, NativeEvidence } from './NativeEntries';
import { ActionCenter, MyWork } from './NativeDaily';
import type { ChatTurn } from './NativeChat';

const NativeSprints = lazy(() => import('./NativeSprints'));
const NativePeople = lazy(() => import('./NativePeople'));
const NativeReviews = lazy(() => import('./NativeReviews'));
const NativeIntegrations = lazy(() => import('./NativeIntegrations'));
const NativeRepositories = lazy(() => import('./NativeRepositories'));
const NativeChat = lazy(() => import('./NativeChat'));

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
      <div><Typography className="login-description" variant="h4">Work, delivery, and reviews in one workspace.</Typography>
        <p className="login-tagline">Plan sprints, track tickets, log time and run reviews — with a clear view of what needs you today.</p></div>
    </aside>
    <div className="login-content"><Stack className="login-form" spacing={2.5} component="form" onSubmit={event => { event.preventDefault(); void submit(); }}>
      <div><Typography variant="h4" component="h1">{mode === 'login' ? 'Welcome back' : mode === 'invite' ? 'Accept invitation' : 'Reset password'}</Typography>
        <Typography color="text.secondary" sx={{ mt: 0.5 }}>{mode === 'login' ? 'Sign in to continue to your workspace.' : 'Paste your token and choose a new password.'}</Typography></div>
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
  { id: 'overview', group: 'Workspace', label: 'Overview', icon: DashboardOutlinedIcon, permission: 'work.read', description: 'A snapshot of your project: what is moving, what is stuck, and where the sprint stands.' },
  { id: 'my-work', group: 'Workspace', label: 'My Work', icon: EventAvailableOutlinedIcon, permission: 'work.read', description: 'Your assigned items and your own time, check-ins and leave in one place.' },
  { id: 'actions', group: 'Workspace', label: 'Action Center', icon: NotificationsNoneOutlinedIcon, permission: 'work.read', description: 'Notifications and approvals that are waiting on you.' },
  { id: 'chat', group: 'Workspace', label: 'Chat', icon: ChatBubbleOutlineRoundedIcon, permission: 'work.read', description: 'Ask about tickets and sprints in the selected project.' },
  { id: 'work-items', group: 'Delivery', label: 'Work Items', icon: ViewKanbanOutlinedIcon, permission: 'work.read', description: 'Every ticket and action in the project. Drag cards between columns or switch to the list.' },
  { id: 'sprints', group: 'Delivery', label: 'Sprints', icon: TimelineOutlinedIcon, permission: 'work.read', description: 'Pick a sprint to see its progress, burndown, scope and retrospective.' },
  { id: 'repositories', group: 'Delivery', label: 'Repositories', icon: AccountTreeOutlinedIcon, permission: 'work.read', description: 'GitHub repositories connected to the projects you can access.' },
  { id: 'work-entries', group: 'Records', label: 'Work Entries', icon: WorkHistoryOutlinedIcon, permission: 'work.read', description: 'Worklogs, check-ins, attendance and leave — submit new entries and review their approval state.' },
  { id: 'reviews', group: 'Performance', label: 'Reviews', icon: RateReviewOutlinedIcon, permission: 'review.read', description: 'Performance review cycles: self reviews, manager feedback and published results.' },
  { id: 'history', group: 'Records', label: 'Evidence', icon: FactCheckOutlinedIcon, permission: 'ai.read', description: 'An audit trail of approved work records for this project.' },
  { id: 'directory', group: 'Settings', label: 'People & Projects', icon: GroupsOutlinedIcon, permission: 'project.manage', description: 'Project members, handovers and — for admins — people, units, projects and roles.' },
  { id: 'integrations', group: 'Settings', label: 'Integrations', icon: ExtensionOutlinedIcon, permission: 'work.read', description: 'Connect GitHub and configure Google Chat.' },
];

function Workspace({ actor, logout }: { actor: Actor; logout: () => Promise<void> }) {
  const [selectedProject, setSelectedProject] = useState('');
  const [logoutError, setLogoutError] = useState('');
  const [menuOpen, setMenuOpen] = useState(false);
  const [profileAnchor, setProfileAnchor] = useState<HTMLElement | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [paletteQuery, setPaletteQuery] = useState('');
  const [chatThreads, setChatThreads] = useState<Record<string, ChatTurn[]>>({});
  const [colorMode, setColorMode] = useState<'system' | 'light' | 'dark'>(() => {
    const saved = localStorage.getItem('acuity-color-mode');
    return saved === 'light' || saved === 'dark' ? saved : 'system';
  });
  const location = useLocation();
  const navigate = useNavigate();
  const [requestedView, workItemId] = location.pathname.split('/').slice(1);
  const aliases: Record<string, string> = { admin: 'directory', leave: 'work-entries', daily: 'my-work', retros: 'sprints', projects: 'overview', work: 'work-entries', board: 'work-items', tickets: 'work-items', notifications: 'actions', github: 'integrations' };
  const view = aliases[requestedView] || requestedView;
  const integrationProvider = requestedView === 'github' ? 'github' : workItemId;
  const workItemsMode = new URLSearchParams(location.search).get('view') === 'board' || requestedView === 'board' ? 'board' : 'list';
  const menu = navigation.filter(item => can(actor, item.permission));
  const modules = [...new Set(menu.map(item => item.group))];
  const currentView = view ? menu.find(item => item.id === view) : menu[0];
  const paletteItems = menu.filter(item => `${item.group} ${item.label}`.toLowerCase().includes(paletteQuery.trim().toLowerCase()));
  const projects = useList<Project>('/projects', can(actor, 'work.read'));
  const linkedItem = useRecord<WorkItem>(`/work-items/${workItemId}`, !!workItemId && currentView?.id === 'work-items');
  const overviewProject = view === 'overview' ? new URLSearchParams(location.search).get('project') : null;
  const project = projects.data?.find(row => row.id === (linkedItem.data?.project_id || overviewProject || selectedProject)) || projects.data?.[0];
  const members = useList<Membership>(`/projects/${project?.id}/memberships`, !!project);
  const manages = !!project && can(actor, 'project.manage') && (actor.roles.includes('ADMIN') ||
    (actor.roles.includes('MANAGER') && members.data?.some(member => member.user_id === actor.userId && member.role === 'manager') === true));
  const projectScoped = !!currentView && (['overview', 'my-work', 'actions', 'chat', 'work-items', 'sprints', 'work-entries', 'history', 'directory'].includes(currentView.id) || (currentView.id === 'integrations' && integrationProvider === 'github'));
  const quickActions = [
    ...(project && can(actor, 'work.write') ? [{ label: 'Create work item', path: '/work-items?create=1' }, { label: 'Log work', path: '/work-entries?kind=worklog' }, { label: 'Check in', path: '/work-entries?kind=checkin' }, { label: 'Request leave', path: '/work-entries?kind=leave' }] : []),
    ...(project && can(actor, 'work.read') ? [{ label: 'View sprint', path: '/sprints' }, { label: 'Ask about delivery', path: '/chat' }] : []),
    ...(can(actor, 'review.read') ? [{ label: 'Open reviews', path: '/reviews' }] : []),
  ];
  const matchingActions = quickActions.filter(item => item.label.toLowerCase().includes(paletteQuery.trim().toLowerCase()));

  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        const target = event.target;
        if (target instanceof HTMLElement && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))) return;
        event.preventDefault();
        setPaletteOpen(true);
      }
    }
    window.addEventListener('keydown', shortcut);
    return () => window.removeEventListener('keydown', shortcut);
  }, []);

  useEffect(() => {
    setMenuOpen(false);
    setProfileAnchor(null);
    setPaletteOpen(false);
  }, [location.pathname, location.search]);

  async function signOut() {
    try { await logout(); }
    catch (error) { setLogoutError(error instanceof Error ? error.message : 'Could not sign out'); }
  }

  function selectMode(next: 'system' | 'light' | 'dark') {
    localStorage.setItem('acuity-color-mode', next);
    setColorMode(next);
    window.dispatchEvent(new CustomEvent('acuity-color-mode', { detail: next }));
  }

  let page;
  switch (currentView?.id) {
    case 'chat': {
      const thread = project?.id || 'workspace';
      page = <NativeChat key={thread} project={project} canReadReviews={can(actor, 'review.read')} turns={chatThreads[thread] || []}
        onAnswer={turn => setChatThreads(threads => ({ ...threads, [thread]: [...(threads[thread] || []), turn] }))}
        onClear={() => setChatThreads(threads => ({ ...threads, [thread]: [] }))} />;
      break;
    }
    case 'reviews': page = <NativeReviews actor={actor} />; break;
    case 'history': page = <NativeEvidence project={project} />; break;
    case 'actions': page = <ActionCenter actor={actor} project={project} manages={manages} />; break;
    case 'my-work': page = <MyWork actor={actor} project={project} />; break;
    case 'repositories': page = <NativeRepositories actor={actor} projects={projects.data || []} repositoryKey={workItemId} />; break;
    case 'directory': page = <NativePeople actor={actor} project={project} members={members.data || []} manages={manages} />; break;
    case 'integrations': page = <NativeIntegrations actor={actor} project={project} provider={integrationProvider} />; break;
    case 'work-entries': page = <NativeEntries actor={actor} project={project} members={members.data || []} manages={manages} />; break;
    case 'overview': if (project) page = <Overview key={project.id} project={project} actor={actor} />; break;
    case 'work-items':
      if (project) page = <WorkItems key={project.id} actor={actor} project={project} manages={manages} members={members.data || []} mode={workItemsMode} itemId={workItemId} />;
      break;
    case 'sprints': if (project) page = <NativeSprints key={project.id} actor={actor} project={project} manages={manages} />; break;
  }

  return <div className="app-shell">
    <a className="skip-link" href="#workspace-content">Skip to content</a>
    <div className="workspace-main">
      <header className="workspace-topbar">
        <div className="header-identity">
          <IconButton className="mobile-menu-button" aria-label="Open navigation" aria-expanded={menuOpen} onClick={() => setMenuOpen(open => !open)}><MenuIcon /></IconButton>
          <Link className="header-brand" to="/overview"><span className="brand-mark" aria-hidden="true">A</span>AcuityFlow</Link>
          {view === 'repositories' ? <Typography variant="subtitle2">All permitted repositories</Typography> : project && (view !== 'integrations' || integrationProvider === 'github') ? <TextField className="project-selector" select size="small" label="Project" value={project.id} onChange={event => { setSelectedProject(event.target.value); if (overviewProject || (workItemId && view !== 'integrations')) navigate(view === 'work-items' ? workItemsUrl(workItemsMode) : `/${currentView?.id}`); }}>
            {projects.data?.map(row => <MenuItem key={row.id} value={row.id}>{row.name}</MenuItem>)}
          </TextField> : null}
        </div>
        <nav className="module-nav" aria-label="Modules">
          {modules.map(group => {
            const items = menu.filter(item => item.group === group);
            const active = currentView?.group === group ? 'module-active' : undefined;
            return <Button key={group} className={active} component={Link} to={`/${items[0].id}`} aria-current={currentView?.group === group ? 'page' : undefined}>{group}</Button>;
          })}
        </nav>
        <div className="header-actions">
          <Button className="command-launch" variant="outlined" size="small" aria-label="Search destinations and actions" startIcon={<SearchRoundedIcon />} onClick={() => setPaletteOpen(true)}><span>Search</span><kbd>Ctrl K</kbd></Button>
          {can(actor, 'work.read') && <Tooltip title="Action Center"><IconButton aria-label="Action Center" component={Link} to="/actions"><NotificationsNoneOutlinedIcon /></IconButton></Tooltip>}
          <Tooltip title={actor.name}><IconButton aria-label="Account menu" aria-haspopup="menu" aria-expanded={!!profileAnchor} onClick={event => setProfileAnchor(event.currentTarget)}><Avatar name={actor.name} small /></IconButton></Tooltip>
        </div>
      </header>
      {currentView && <nav className="contextual-nav" aria-label={`${currentView.group} destinations`}>
        {menu.filter(item => item.group === currentView.group).map(item => <Link key={item.id} to={`/${item.id}`} className={item.id === currentView.id ? 'context-link active' : 'context-link'} aria-current={item.id === currentView.id ? 'page' : undefined}>{item.label}</Link>)}
      </nav>}
      <main className="workspace-content" id="workspace-content">
        {currentView?.id !== 'overview' && <div className="page-heading">
          <div>
            <div className="eyebrow">{currentView?.group || 'Workspace'}</div>
            <Typography component="h1" variant="h4">{currentView?.label || 'Workspace'}</Typography>
            {currentView && !workItemId && <div className="page-sub">{currentView.description}</div>}
          </div>
          {currentView?.id === 'work-items' && project && !workItemId && <ToggleButtonGroup
            aria-label="Work items view" size="small" exclusive value={workItemsMode}
            onChange={(_, mode: WorkItemsMode | null) => { if (mode) { const params = new URLSearchParams(location.search); if (mode === 'board') params.set('view', 'board'); else params.delete('view'); navigate(`/work-items${params.size ? `?${params}` : ''}`); } }}>
            <ToggleButton value="list">Table</ToggleButton>
            <ToggleButton value="board">Board</ToggleButton>
          </ToggleButtonGroup>}
        </div>}
        {logoutError && <Alert severity="error">{logoutError}</Alert>}
        {projects.error && <Alert severity="error">{projects.error.message}</Alert>}
        {members.error && <Alert severity="error">{members.error.message}</Alert>}
        <Suspense fallback={<Feedback loading />}>{page || <Feedback loading={!!currentView && can(actor, 'work.read') && projects.isPending && !projects.isError}>
          <Alert severity={view && !currentView ? 'warning' : 'info'}>{view && !currentView ? 'You do not have access to this page.' : currentView ? 'No projects are available to your account.' : 'Your account has no workspace permissions.'}</Alert>
        </Feedback>}</Suspense>
      </main>
    </div>
    <Menu anchorEl={profileAnchor} open={!!profileAnchor} onClose={() => setProfileAnchor(null)}>
      <MenuItem disabled>{actor.name}</MenuItem>
      {can(actor, 'work.read') && <MenuItem component={Link} to="/integrations" onClick={() => setProfileAnchor(null)}>Connections</MenuItem>}
      {can(actor, 'project.manage') && <MenuItem component={Link} to="/directory" onClick={() => setProfileAnchor(null)}>Administration</MenuItem>}
      <MenuItem disableRipple sx={{ cursor: 'default' }}><TextField select size="small" label="Theme" value={colorMode} onChange={event => selectMode(event.target.value as 'system' | 'light' | 'dark')} sx={{ minWidth: 180 }}>
        <MenuItem value="system">System</MenuItem><MenuItem value="light">Light</MenuItem><MenuItem value="dark">Dark</MenuItem>
      </TextField></MenuItem>
      <MenuItem onClick={() => { setProfileAnchor(null); void signOut(); }}><LogoutRoundedIcon fontSize="small" sx={{ mr: 1 }} />Sign out</MenuItem>
    </Menu>
    <Drawer anchor="left" open={menuOpen} onClose={() => setMenuOpen(false)}>
      <div className="mobile-modules"><Link className="header-brand" to="/overview" onClick={() => setMenuOpen(false)}><span className="brand-mark" aria-hidden="true">A</span>AcuityFlow</Link>
        <nav aria-label="All destinations">{modules.map(group => <section key={group}><h2>{group}</h2>{menu.filter(item => item.group === group).map(item => <Link key={item.id} to={`/${item.id}`} aria-current={item.id === currentView?.id ? 'page' : undefined} onClick={() => setMenuOpen(false)}><item.icon fontSize="small" />{item.label}</Link>)}</section>)}</nav>
      </div>
    </Drawer>
    <Dialog open={paletteOpen} onClose={() => setPaletteOpen(false)} fullWidth maxWidth="sm" aria-labelledby="command-title">
      <DialogTitle id="command-title">Go to a destination</DialogTitle>
      <DialogContent><TextField autoFocus fullWidth size="small" label="Search permitted destinations" value={paletteQuery} onChange={event => setPaletteQuery(event.target.value)} sx={{ mt: 1 }} />
        <div className="command-results">
          {paletteItems.map(item => <Link key={item.id} to={`/${item.id}`} onClick={() => { setPaletteOpen(false); setPaletteQuery(''); }}><item.icon fontSize="small" /><span>{item.label}<small>{item.group}</small></span></Link>)}
          {matchingActions.map(item => <Link key={item.path} to={item.path} onClick={() => { setPaletteOpen(false); setPaletteQuery(''); }}><SearchRoundedIcon fontSize="small" /><span>{item.label}<small>Quick action</small></span></Link>)}
          {!paletteItems.length && !matchingActions.length && <p>No matching destinations or actions.</p>}
        </div>
      </DialogContent>
    </Dialog>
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
