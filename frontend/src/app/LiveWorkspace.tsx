import { Alert, Box, Button, Card, CardContent, LinearProgress, MenuItem, Stack, TextField, Typography } from '@mui/material';
import DashboardOutlinedIcon from '@mui/icons-material/DashboardOutlined';
import ViewKanbanOutlinedIcon from '@mui/icons-material/ViewKanbanOutlined';
import ConfirmationNumberOutlinedIcon from '@mui/icons-material/ConfirmationNumberOutlined';
import TimelineOutlinedIcon from '@mui/icons-material/TimelineOutlined';
import RateReviewOutlinedIcon from '@mui/icons-material/RateReviewOutlined';
import EventAvailableOutlinedIcon from '@mui/icons-material/EventAvailableOutlined';
import HistoryOutlinedIcon from '@mui/icons-material/HistoryOutlined';
import AutoAwesomeOutlinedIcon from '@mui/icons-material/AutoAwesomeOutlined';
import AdminPanelSettingsOutlinedIcon from '@mui/icons-material/AdminPanelSettingsOutlined';
import FolderOutlinedIcon from '@mui/icons-material/FolderOutlined';
import TodayOutlinedIcon from '@mui/icons-material/TodayOutlined';
import GroupsOutlinedIcon from '@mui/icons-material/GroupsOutlined';
import NotificationsNoneOutlinedIcon from '@mui/icons-material/NotificationsNoneOutlined';
import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import LiveReviews from './LiveReviews';
import LiveHistory from './LiveHistory';
import LiveLeave from './LiveLeave';
import LiveSprints from './LiveSprints';
import LiveNotifications from './LiveNotifications';
import LiveTicketDetail from './LiveTicketDetail';
import LiveGithub from './LiveGithub';

type Session = { employeeId: string; name: string; role: string; organisationId: string; memberships: { organisationId: string; role: string }[] };
type Project = { id: string; name: string; provider: string; providerType: string; projectRole: 'MANAGER' | 'CONTRIBUTOR' };
type Ticket = { id: string; projectId: string; title: string; status: string; severity: string; version: number; assigneeIds: string[]; createdBy: string | null };
type Mutation = Ticket | { status: 'PENDING_SIMULATED_SYNC'; commandId: string; ticket: Ticket };
type Integration = { id: string; projectIds: string[]; mode: string };
type Employee = { id: string; name: string; email: string; status: string; role: string | null; pendingInvite?: boolean };
type WorkCalendar = { id: string; name: string; timezone: string };
type Dashboard = { localDate: string; ticketCount: number; openCount: number; completedTodayCount: number; ageingTicketIds: string[]; activeSprint: { completionPct: number | null } | null };
type Checkin = { id: string; state: string; summary: string; version: number; local_date: string; non_ticket_notes?: string; tomorrow_plan?: string; blocker_notes?: string | null };
type Report = { id: string; version: number; local_date: string; facts: { checkinState: string; openTicketIds: string[]; blockedTicketIds: string[]; completedTodayIds: string[] } };
type AssistantReply = { conversationId: string; answer: string; citations: { type: string; id: string }[]; mode: string };
type ActionProposal = { id: string; ticket_id: string; expected_version: number; current_status: string; changes: { canonical_status: string; blocker_reason?: string }; provider: string; consequence: string; status: string };
type TicketDependency = { id: string; to_ticket_id: string };

function message(error: unknown) { return error instanceof Error ? error.message : 'Request failed'; }

function ManualTicketControls({ ticket, tickets, employees, canManage, onChanged }: { ticket: Ticket; tickets: Ticket[]; employees: Employee[]; canManage: boolean; onChanged: () => Promise<void> }) {
  const [assigneeId, setAssigneeId] = useState(ticket.assigneeIds[0] || '');
  const [comment, setComment] = useState('');
  const [comments, setComments] = useState<{ id: string; body: string; authorEmployeeId: string }[]>([]);
  const [dependencies, setDependencies] = useState<TicketDependency[]>([]);
  const [blockedById, setBlockedById] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function loadComments() {
    try { setComments(await api(`/tickets/${ticket.id}/comments`)); setError(''); }
    catch (error) { setError(message(error)); }
  }
  async function assign() {
    setBusy(true); setError('');
    try {
      await api(`/tickets/${ticket.id}/assignees`, { method: 'PUT', body: JSON.stringify({ version: ticket.version, employee_ids: assigneeId ? [assigneeId] : [] }) });
      await onChanged();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }
  async function postComment() {
    setBusy(true); setError('');
    try {
      await api(`/tickets/${ticket.id}/comments`, { method: 'POST', body: JSON.stringify({ body: comment.trim() }) });
      setComment(''); await loadComments(); await onChanged();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }
  async function loadDependencies() {
    try { setDependencies(await api<TicketDependency[]>(`/tickets/${ticket.id}/dependencies`)); setError(''); }
    catch (error) { setError(message(error)); }
  }
  async function addDependency() {
    setBusy(true); setError('');
    try {
      await api(`/tickets/${ticket.id}/dependencies`, { method: 'POST', body: JSON.stringify({ version: ticket.version, blocked_by_id: blockedById }) });
      setBlockedById(''); await onChanged(); await loadDependencies();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }
  async function removeDependency(dependencyId: string) {
    setBusy(true); setError('');
    try {
      await api(`/tickets/${ticket.id}/dependencies/${dependencyId}`, { method: 'DELETE', body: JSON.stringify({ version: ticket.version }) });
      await onChanged(); await loadDependencies();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }
  return <Stack spacing={1} sx={{ mt: 1 }}>
    {error && <Alert severity="error">{error}</Alert>}
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
      {canManage && <><TextField select size="small" label="Assignee" value={assigneeId} onChange={event => setAssigneeId(event.target.value)} sx={{ minWidth: 190 }}>
        <MenuItem value="">Unassigned</MenuItem>
        {employees.map(employee => <MenuItem key={employee.id} value={employee.id}>{employee.name}</MenuItem>)}
      </TextField>
      <Button size="small" disabled={busy} onClick={assign}>Set assignee</Button></>}
      <Button size="small" disabled={busy} onClick={loadComments}>Show comments</Button>
      <Button size="small" disabled={busy} onClick={loadDependencies}>Show dependencies</Button>
    </Stack>
    {comments.map(item => <Typography variant="body2" key={item.id}>{employees.find(employee => employee.id === item.authorEmployeeId)?.name || item.authorEmployeeId}: {item.body}</Typography>)}
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
      <TextField size="small" label="New comment" value={comment} onChange={event => setComment(event.target.value)} fullWidth />
      <Button size="small" disabled={busy || !comment.trim()} onClick={postComment}>Comment</Button>
    </Stack>
    {dependencies.map(item => <Stack key={item.id} direction="row" spacing={1} alignItems="center"><Typography variant="body2">Blocked by {tickets.find(row => row.id === item.to_ticket_id)?.title || item.to_ticket_id}</Typography>{canManage && <Button size="small" disabled={busy} onClick={() => removeDependency(item.id)}>Remove</Button>}</Stack>)}
    {canManage && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
      <TextField select size="small" label="Blocked by" value={blockedById} onChange={event => setBlockedById(event.target.value)} sx={{ minWidth: 190 }}><MenuItem value="">Select ticket</MenuItem>{tickets.filter(item => item.id !== ticket.id && !dependencies.some(dep => dep.to_ticket_id === item.id)).map(item => <MenuItem key={item.id} value={item.id}>{item.title}</MenuItem>)}</TextField>
      <Button size="small" disabled={busy || !blockedById} onClick={addDependency}>Add dependency</Button>
    </Stack>}
  </Stack>;
}

export default function LiveWorkspace() {
  const location = useLocation();
  const navigate = useNavigate();
  const view = location.pathname.split('/')[1] || 'overview';
  const detailTicketId = location.pathname.split('/')[2] || '';
  const setView = (next: string) => navigate(`/${next}`);
  const [openTicketId, setOpenTicketId] = useState('');
  const [ticketSearch, setTicketSearch] = useState('');
  const [globalSearch, setGlobalSearch] = useState('');
  const [session, setSession] = useState<Session | null>(null);
  const [sessionLoading, setSessionLoading] = useState(true);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [projects, setProjects] = useState<Project[]>([]);
  const [integrations, setIntegrations] = useState<Integration[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [calendars, setCalendars] = useState<WorkCalendar[]>([]);
  const [newProjectName, setNewProjectName] = useState('');
  const [newProjectManager, setNewProjectManager] = useState('');
  const [newProjectMember, setNewProjectMember] = useState('');
  const [newProjectCalendar, setNewProjectCalendar] = useState('');
  const [newProjectTimezone, setNewProjectTimezone] = useState('Asia/Kolkata');
  const [issuedToken, setIssuedToken] = useState('');
  const [personName, setPersonName] = useState('');
  const [personEmail, setPersonEmail] = useState('');
  const [personRole, setPersonRole] = useState('CONTRIBUTOR');
  const [inviteRole, setInviteRole] = useState('CONTRIBUTOR');
  const [directorySearch, setDirectorySearch] = useState('');
  const [inviteToken, setInviteToken] = useState('');
  const [inviteEmail, setInviteEmail] = useState('');
  const [invitePassword, setInvitePassword] = useState('');
  const [resetEmail, setResetEmail] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [resetPassword, setResetPassword] = useState('');
  const [projectId, setProjectId] = useState('');
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [checkins, setCheckins] = useState<Checkin[]>([]);
  const [reports, setReports] = useState<Report[]>([]);
  const [draftText, setDraftText] = useState('');
  const [draftNonTicket, setDraftNonTicket] = useState('');
  const [draftTomorrow, setDraftTomorrow] = useState('');
  const [draftBlocker, setDraftBlocker] = useState('');
  const [question, setQuestion] = useState('');
  const [reply, setReply] = useState<AssistantReply | null>(null);
  const [actionTicketId, setActionTicketId] = useState('');
  const [actionStatus, setActionStatus] = useState('DONE');
  const [actionBlocker, setActionBlocker] = useState('');
  const [actionProposal, setActionProposal] = useState<ActionProposal | null>(null);
  const [conversationId, setConversationId] = useState('');
  const [title, setTitle] = useState('');
  const [githubDescription, setGithubDescription] = useState('');
  const [githubCreationKey, setGithubCreationKey] = useState(() => crypto.randomUUID());
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const result = params.get('github_auth');
    if (!result) return;
    if (result === 'error') setError(params.get('message') || 'GitHub sign-in failed. Try again.');
    if (result === 'linked') setNotice('GitHub account linked. You can now sign in with GitHub.');
    window.history.replaceState(window.history.state, '', window.location.pathname + window.location.hash);
  }, []);
  useEffect(() => {
    if (session && ['admin', 'directory'].includes(view) && session.role !== 'ADMIN') navigate('/overview', { replace: true });
  }, [session, view, navigate]);

  async function refresh() {
    const rows = await api<Project[]>('/projects');
    setProjects(rows);
    setProjectId(current => current || rows[0]?.id || '');
    setTickets(await api<Ticket[]>('/tickets'));
    setIntegrations(await api<Integration[]>('/integrations'));
    setEmployees(await api<Employee[]>('/employees'));
  }

  async function refreshProject(selectedProjectId: string) {
    const [summary, ownCheckins, ownReports] = await Promise.all([
      api<Dashboard>(`/dashboard?project_id=${encodeURIComponent(selectedProjectId)}`),
      api<Checkin[]>(`/checkins?project_id=${encodeURIComponent(selectedProjectId)}`),
      api<Report[]>(`/reports?project_id=${encodeURIComponent(selectedProjectId)}`),
    ]);
    setDashboard(summary); setCheckins(ownCheckins); setReports(ownReports);
    const todayDraft = ownCheckins.find(item => item.state === 'DRAFT' && item.local_date === summary.localDate);
    setDraftText(todayDraft?.summary || '');
    setDraftNonTicket(todayDraft?.non_ticket_notes || '');
    setDraftTomorrow(todayDraft?.tomorrow_plan || '');
    setDraftBlocker(todayDraft?.blocker_notes || '');
  }

  useEffect(() => {
    if (!session || !projectId) return;
    setReply(null); setConversationId(''); setActionProposal(null); setActionTicketId('');
    refreshProject(projectId).catch(error => setError(message(error)));
  }, [session, projectId]);

  useEffect(() => {
    if (session?.role !== 'ADMIN') return;
    api<WorkCalendar[]>('/work-calendars').then(rows => { setCalendars(rows); setNewProjectCalendar(current => current || rows[0]?.id || ''); }).catch(error => setError(message(error)));
  }, [session]);

  useEffect(() => {
    let active = true;
    api<Session>('/me').then(async current => {
      if (!active) return;
      setSession(current);
      await refresh();
    }).catch(error => { if (active && (error as { status?: number })?.status !== 401) setError(message(error)); }).finally(() => { if (active) setSessionLoading(false); });
    return () => { active = false; };
  }, []);

  async function signIn() {
    setBusy(true); setError('');
    try {
      const current = await api<Session>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) });
      setSession(current); setPassword(''); await refresh();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  function startGithub(intent: 'login' | 'link') {
    window.location.assign(`/api/v1/auth/github/start?intent=${intent}`);
  }

  async function signOut() {
    setBusy(true); setError('');
    try { await api<void>('/auth/logout', { method: 'POST' }); setSession(null); setProjects([]); setTickets([]); setIntegrations([]); setEmployees([]); setDashboard(null); setCheckins([]); setReports([]); }
    catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function switchOrganisation(organisationId: string) {
    setBusy(true); setError('');
    try {
      const current = await api<Session>('/auth/switch-organisation', { method: 'POST', body: JSON.stringify({ organisation_id: organisationId }) });
      setSession(current); setProjectId(''); await refresh();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function issueInvite(employeeId: string, role = 'CONTRIBUTOR') {
    setBusy(true); setError('');
    try {
      const invitation = await api<{ demoToken: string }>('/invitations', { method: 'POST', body: JSON.stringify({ employee_id: employeeId, role }) });
      setIssuedToken(invitation.demoToken);
      await refresh();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function addPerson() {
    setBusy(true); setError(''); setNotice('');
    try {
      const employee = await api<Employee>('/employees', { method: 'POST', body: JSON.stringify({ name: personName.trim(), email: personEmail.trim() }) });
      setPersonName(''); setPersonEmail('');
      await refresh();
      try {
        const invitation = await api<{ demoToken: string }>('/invitations', { method: 'POST', body: JSON.stringify({ employee_id: employee.id, role: personRole }) });
        setIssuedToken(invitation.demoToken);
        setNotice('Person added. Share the invitation token with them to complete access.');
        await refresh();
      } catch (inviteError) {
        setError(`Person added, but invitation failed: ${message(inviteError)}. You can retry below.`);
      }
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function syncIntegration(connectionId: string) {
    setBusy(true); setError(''); setNotice('');
    try {
      await api(`/integrations/${connectionId}/sync`, { method: 'POST' });
      await refresh();
      if (projectId) await refreshProject(projectId);
      setNotice('Simulated integration synced.');
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function acceptInvite() {
    setBusy(true); setError('');
    try {
      await api(`/invitations/${encodeURIComponent(inviteToken)}/accept`, { method: 'POST', body: JSON.stringify({ email: inviteEmail, password: invitePassword }) });
      setNotice('Invitation accepted. Sign in with the new password.'); setInviteToken(''); setInvitePassword(''); setEmail(inviteEmail);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function requestReset() {
    setBusy(true); setError('');
    try {
      const response = await api<{ demoToken: string | null }>('/auth/password-reset/request', { method: 'POST', body: JSON.stringify({ email: resetEmail }) });
      if (response.demoToken) { setResetToken(response.demoToken); setNotice('Local demo reset token issued. It expires in 30 minutes.'); }
      else setNotice('Request accepted. No local token was issued for this address.');
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function completeReset() {
    setBusy(true); setError('');
    try {
      await api('/auth/password-reset/complete', { method: 'POST', body: JSON.stringify({ token: resetToken, password: resetPassword }) });
      setNotice('Password updated and previous sessions revoked. Sign in with the new password.');
      setEmail(resetEmail); setResetToken(''); setResetPassword('');
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function addTicket() {
    if (!projectId || !title.trim()) return;
    setBusy(true); setError('');
    try {
      const github = selected?.provider?.toUpperCase() === 'GITHUB';
      await api<Ticket>('/tickets', { method: 'POST', headers: github ? { 'Idempotency-Key': githubCreationKey } : {}, body: JSON.stringify({ project_id: projectId, title: title.trim(), ...(github ? { description: githubDescription } : {}) }) });
      setTitle(''); setGithubDescription(''); setGithubCreationKey(crypto.randomUUID()); await refresh();
      await refreshProject(projectId);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function createProject() {
    setBusy(true); setError('');
    try {
      const project = await api<{ id: string }>('/projects', { method: 'POST', body: JSON.stringify({ name: newProjectName.trim(), timezone: newProjectTimezone.trim(), calendar_id: newProjectCalendar, manager_ids: newProjectManager ? [newProjectManager] : [], member_ids: newProjectMember ? [newProjectMember] : [], primary_manager_id: newProjectManager || null, worklog_required: true }) });
      setNewProjectName(''); await refresh(); setProjectId(project.id);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function completeTicket(ticket: Ticket) {
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api<Mutation>(`/tickets/${ticket.id}`, { method: 'PATCH', body: JSON.stringify({ version: ticket.version, status: 'DONE' }) });
      if ('commandId' in result) setNotice(`Simulated provider write queued (${result.commandId}). A manager can run simulated sync.`);
      await refresh();
      await refreshProject(projectId);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function refreshProviderTickets() {
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api<{ checked: number; updated: number }>(`/projects/${encodeURIComponent(projectId)}/sync`, { method: 'POST' });
      await refresh();
      await refreshProject(projectId);
      setNotice(`Simulated refresh checked ${result.checked} ticket(s) and updated ${result.updated}.`);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function syncProject() {
    setBusy(true); setError(''); setNotice('');
    try {
      const connection = integrations.find(item => item.projectIds.includes(projectId));
      if (!connection) throw new Error('No simulated connection for this project.');
      const result = await api<{ mode: string; applied: string[]; conflicts: string[] }>(`/integrations/${connection.id}/sync`, { method: 'POST' });
      setNotice(`Simulated sync applied ${result.applied.length} write(s); ${result.conflicts.length} conflict(s).`);
      await refresh();
      await refreshProject(projectId);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function runDailyJob(jobType: 'DAILY_CHECKIN' | 'DAILY_REPORT') {
    if (!dashboard) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const result = await api<{ created: number; deduplicated: boolean }>('/jobs/run-now', { method: 'POST', body: JSON.stringify({ project_id: projectId, local_date: dashboard.localDate, job_type: jobType }) });
      setNotice(`${jobType === 'DAILY_CHECKIN' ? 'Check-in' : 'Report'} job ${result.deduplicated ? 'already ran' : `created ${result.created} record(s)`}. Local delivery only.`);
      await refreshProject(projectId);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function submitDailyCheckin(checkin: Checkin) {
    setBusy(true); setError('');
    try {
      await api<Checkin>(`/checkins/${checkin.id}/submit`, { method: 'POST', body: JSON.stringify({ version: checkin.version, summary: draftText, non_ticket_notes: draftNonTicket, tomorrow_plan: draftTomorrow, blocker_notes: draftBlocker || null }) });
      setNotice('Check-in submitted. A later report run can create a revised report.');
      await refreshProject(projectId);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function askAssistant() {
    if (!question.trim()) return;
    setBusy(true); setError('');
    try {
      const answer = await api<AssistantReply>('/ai/messages', { method: 'POST', body: JSON.stringify({ project_id: projectId, question: question.trim(), ...(conversationId ? { conversation_id: conversationId } : {}) }) });
      setReply(answer); setConversationId(answer.conversationId);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function proposeAction() {
    const ticket = tickets.find(item => item.id === actionTicketId);
    if (!ticket) return;
    setBusy(true); setError('');
    try {
      setActionProposal(await api<ActionProposal>('/ai/actions/proposals', { method: 'POST', body: JSON.stringify({ ticket_id: ticket.id, version: ticket.version, status: actionStatus, ...(actionStatus === 'BLOCKED' ? { blocker_reason: actionBlocker } : {}) }) }));
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function decideAction(decision: 'confirm' | 'dismiss') {
    if (!actionProposal) return;
    setBusy(true); setError('');
    try {
      await api(`/ai/actions/proposals/${actionProposal.id}/${decision}`, { method: 'POST' });
      setNotice(decision === 'confirm' ? 'Confirmed ticket update applied.' : 'Proposal dismissed.');
      setActionProposal(null); await refresh(); await refreshProject(projectId);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  const selected = projects.find(project => project.id === projectId);
  const shown = tickets.filter(ticket => ticket.projectId === projectId);
  const filteredTickets = shown.filter(ticket => `${ticket.title} ${ticket.id} ${ticket.status}`.toLowerCase().includes(ticketSearch.toLowerCase()));
  const draft = checkins.find(item => item.state === 'DRAFT' && item.local_date === dashboard?.localDate);
  const latestReport = reports.at(-1);
  const nav = [
    { id: 'overview', label: 'Overview', icon: DashboardOutlinedIcon },
    { id: 'projects', label: 'Projects', icon: FolderOutlinedIcon },
    { id: 'board', label: 'Board', icon: ViewKanbanOutlinedIcon },
    { id: 'tickets', label: 'Tickets', icon: ConfirmationNumberOutlinedIcon },
    { id: 'github', label: 'GitHub', icon: FolderOutlinedIcon },
    { id: 'sprints', label: 'Sprints', icon: TimelineOutlinedIcon },
    { id: 'daily', label: 'Check-ins & reports', icon: TodayOutlinedIcon },
    { id: 'retros', label: 'Retrospectives', icon: HistoryOutlinedIcon },
    { id: 'reviews', label: 'Reviews', icon: RateReviewOutlinedIcon },
    { id: 'leave', label: 'Leave & capacity', icon: EventAvailableOutlinedIcon },
    { id: 'history', label: 'My work', icon: HistoryOutlinedIcon },
    { id: 'assistant', label: 'Assistant', icon: AutoAwesomeOutlinedIcon },
    { id: 'notifications', label: 'Notifications', icon: NotificationsNoneOutlinedIcon },
    ...(session?.role === 'ADMIN' ? [{ id: 'directory', label: 'Directory', icon: GroupsOutlinedIcon }] : []),
    ...(session?.role === 'ADMIN' ? [{ id: 'admin', label: 'Administration', icon: AdminPanelSettingsOutlinedIcon }] : []),
  ];
  const currentTitle = detailTicketId && view === 'tickets' ? 'Ticket detail' : nav.find(item => item.id === view)?.label || 'Overview';
  const ticketCard = (ticket: Ticket) => <Card key={ticket.id}><CardContent>
    <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={2}>
      <Box><Typography variant="caption" color="text.secondary">{ticket.id}</Typography><Typography variant="h6">{ticket.title}</Typography></Box>
      <Box><span className={`status-tag ${ticket.status === 'DONE' ? 'done' : ticket.status === 'BLOCKED' ? 'blocked' : ''}`}>{ticket.status.replaceAll('_', ' ')}</span></Box>
    </Stack>
    <Typography variant="body2" color="text.secondary" sx={{ mt: 1, mb: 2 }}>Severity {ticket.severity} · Version {ticket.version} · {ticket.assigneeIds.length ? ticket.assigneeIds.map(id => employees.find(row => row.id === id)?.name || id).join(', ') : 'Unassigned'}</Typography>
    {ticket.status !== 'DONE' && (selected?.projectRole === 'MANAGER' || ticket.assigneeIds.includes(session!.employeeId) || ticket.createdBy === session!.employeeId) && <Button size="small" variant="outlined" disabled={busy} onClick={() => completeTicket(ticket)}>Mark done</Button>}
    {selected?.provider === 'MANUAL' && <ManualTicketControls ticket={ticket} tickets={shown} employees={employees} canManage={selected.projectRole === 'MANAGER' || session?.role === 'ADMIN'} onChanged={async () => { await refresh(); await refreshProject(projectId); }} />}
  </CardContent></Card>;

  if (sessionLoading) return <Box sx={{ minHeight: '100vh', display: 'grid', placeItems: 'center' }}><Stack alignItems="center" spacing={2}><Typography color="text.secondary">Opening workspace...</Typography><Box sx={{ width: 180 }}><LinearProgress /></Box></Stack></Box>;
  if (!session) return <Box className="login-shell">
    <Box className="login-aside">
      <Box><Box className="brand-mark" sx={{ bgcolor: '#fff', color: '#20282b', mb: 3 }}>A</Box><Typography variant="h4" sx={{ color: '#fff' }}>AcuityFlow</Typography><Typography className="login-description" sx={{ mt: 2, color: '#d7dddd', maxWidth: 370 }}>A clear view of work, delivery, and the people behind it.</Typography></Box>
      <Typography variant="caption" sx={{ color: '#bec9c9' }}>WORKSPACE / DEMO</Typography>
    </Box>
    <Box className="login-content"><Stack spacing={3} className="login-form">
      <Box><Typography className="eyebrow">WELCOME BACK</Typography><Typography variant="h4" sx={{ mt: 1 }}>Sign in</Typography><Typography color="text.secondary" sx={{ mt: 1 }}>Enter your workspace credentials.</Typography></Box>
      {error && <Alert severity="error">{error}</Alert>}{notice && <Alert severity="info">{notice}</Alert>}
      <Stack spacing={2}><TextField label="Email" value={email} onChange={event => setEmail(event.target.value)} autoComplete="username" fullWidth /><TextField label="Password" type="password" value={password} onChange={event => setPassword(event.target.value)} autoComplete="current-password" fullWidth /><Button variant="contained" onClick={signIn} disabled={busy || !email.trim() || !password} fullWidth>Sign in</Button><Button variant="outlined" onClick={() => startGithub('login')} disabled={busy} fullWidth>Continue with GitHub</Button><Typography variant="caption" color="text.secondary">First time? Sign in with your AcuityFlow account, then link GitHub from the workspace header.</Typography></Stack>
      <Card><CardContent><Stack spacing={1.5}><Typography variant="subtitle1">Accept an invitation</Typography><TextField size="small" label="Invitation token" value={inviteToken} onChange={event => setInviteToken(event.target.value)} /><TextField size="small" label="Invited email" value={inviteEmail} onChange={event => setInviteEmail(event.target.value)} /><TextField size="small" label="New password" type="password" value={invitePassword} onChange={event => setInvitePassword(event.target.value)} /><Button variant="outlined" disabled={busy || !inviteToken || !inviteEmail || invitePassword.length < 12} onClick={acceptInvite}>Accept invitation</Button></Stack></CardContent></Card>
      <Card><CardContent><Stack spacing={1.5}><Typography variant="subtitle1">Reset password</Typography><TextField size="small" label="Account email" value={resetEmail} onChange={event => setResetEmail(event.target.value)} /><Button variant="outlined" disabled={busy || !resetEmail.trim()} onClick={requestReset}>Request local token</Button><TextField size="small" label="Reset token" value={resetToken} onChange={event => setResetToken(event.target.value)} /><TextField size="small" label="New password" type="password" value={resetPassword} onChange={event => setResetPassword(event.target.value)} /><Button variant="outlined" disabled={busy || !resetToken || resetPassword.length < 12} onClick={completeReset}>Update password</Button></Stack></CardContent></Card>
    </Stack></Box>
  </Box>;

  return <Box className="app-shell">
    <Box component="aside" className="app-sidebar">
      <Box className="app-brand"><Box className="brand-mark">A</Box><Box><div className="brand-name">AcuityFlow</div><Typography variant="caption" color="text.secondary">WORKSPACE</Typography></Box></Box>
      <Box component="nav" aria-label="Main navigation">
        <div className="nav-group-label">Workspace</div>
        {nav.map(item => <Box key={item.id}>{item.id === 'daily' && <div className="nav-group-label">Activity</div>}{item.id === 'assistant' && <div className="nav-group-label">Tools</div>}{item.id === 'directory' && <div className="nav-group-label">Organisation</div>}<button className={`nav-item ${view === item.id ? 'active' : ''}`} onClick={() => setView(item.id)}><item.icon />{item.label}</button></Box>)}
      </Box>
      <Box className="sidebar-footer"><Typography variant="body2" sx={{ fontWeight: 650 }}>{session.name}</Typography><Typography variant="caption" color="text.secondary">{session.role.toLowerCase()}</Typography></Box>
    </Box>
    <Box component="main" className="workspace-main">
      <Box className="workspace-topbar">
        <Typography variant="body2" sx={{ fontWeight: 650, color: 'text.secondary' }}>Workspace / <Box component="span" sx={{ color: 'text.primary' }}>{currentTitle}</Box></Typography>
        <Stack direction="row" spacing={1} alignItems="center">
          <TextField size="small" aria-label="Search tickets" placeholder="Search tickets..." value={globalSearch} onChange={event => setGlobalSearch(event.target.value)} onKeyDown={event => { if (event.key === 'Enter') { setTicketSearch(globalSearch); setView('tickets'); } }} sx={{ width: { xs: 140, md: 220 }, bgcolor: '#fff' }} />
          {session.memberships.length > 1 && <TextField select size="small" aria-label="Organisation" value={session.organisationId} onChange={event => switchOrganisation(event.target.value)} sx={{ minWidth: 150 }}>{session.memberships.map(item => <MenuItem key={item.organisationId} value={item.organisationId}>{item.organisationId}</MenuItem>)}</TextField>}
          <Typography variant="caption" color="text.secondary" sx={{ display: { xs: 'none', sm: 'block' } }}>{session.name}</Typography>
          <Button size="small" onClick={() => startGithub('link')} disabled={busy}>Link GitHub</Button>
          <Button size="small" onClick={signOut} disabled={busy}>Sign out</Button>
        </Stack>
      </Box>
      <Box className="workspace-content">
        <Box className="page-heading"><Box><Typography className="eyebrow">ACUITYFLOW / {view.toUpperCase()}</Typography><Typography component="h1" variant="h4" sx={{ mt: 0.5 }}>{currentTitle}</Typography><Typography color="text.secondary" variant="body2" sx={{ mt: 0.75 }}>{view === 'overview' ? 'Your work at a glance.' : view === 'board' ? 'Track work across every stage.' : view === 'admin' ? 'Manage your organisation and projects.' : `Manage ${currentTitle.toLowerCase()} in one place.`}</Typography></Box>
          {['overview', 'board', 'tickets', 'sprints', 'daily', 'assistant'].includes(view) && <TextField select size="small" label="Project" value={projectId} onChange={event => setProjectId(event.target.value)} sx={{ minWidth: 220, maxWidth: 320, bgcolor: '#fff' }}>{projects.map(project => <MenuItem key={project.id} value={project.id}>{project.name} · {project.provider}</MenuItem>)}</TextField>}
        </Box>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}{notice && <Alert severity="info" sx={{ mb: 2 }}>{notice}</Alert>}

        {view === 'github' && <LiveGithub projects={projects} onConnected={refresh} />}

        {view === 'projects' && <Stack spacing={2}>
          {projects.length === 0 && <Card><CardContent><Typography color="text.secondary">No accessible projects yet.</Typography></CardContent></Card>}
          {projects.map(project => {
            const projectTickets = tickets.filter(ticket => ticket.projectId === project.id);
            return <Card key={project.id}><CardContent><Stack direction={{ xs: 'column', md: 'row' }} justifyContent="space-between" gap={2}>
              <Box><Typography variant="caption" color="text.secondary">{project.provider} PROJECT</Typography><Typography variant="h6">{project.name}</Typography><Typography variant="body2" color="text.secondary">{projectTickets.length} tickets · {projectTickets.filter(ticket => ticket.status !== 'DONE').length} open · {project.projectRole.toLowerCase()} access</Typography></Box>
              <Stack direction="row" spacing={1} alignItems="center"><Button size="small" variant="outlined" onClick={() => { setProjectId(project.id); setView('overview'); }}>Overview</Button><Button size="small" variant="outlined" onClick={() => { setProjectId(project.id); setView('sprints'); }}>Sprints</Button><Button size="small" variant="contained" onClick={() => { setProjectId(project.id); setView('tickets'); }}>Tickets</Button></Stack>
            </Stack></CardContent></Card>;
          })}
        </Stack>}

        {view === 'overview' && <Stack spacing={3}>
          <Box className="metric-grid">
            {[
              ['Total tickets', dashboard?.ticketCount ?? shown.length, 'Across this project'],
              ['Open work', dashboard?.openCount ?? shown.filter(item => item.status !== 'DONE').length, 'Needs attention'],
              ['Completed today', dashboard?.completedTodayCount ?? '—', dashboard?.localDate || 'Today'],
              ['Sprint progress', dashboard?.activeSprint?.completionPct == null ? '-' : `${dashboard.activeSprint.completionPct.toFixed(0)}%`, 'Current sprint'],
            ].map(([label, value, detail]) => <Box className="metric-card" key={label}><div className="metric-label">{label}</div><div className="metric-value">{value}</div><div className="metric-detail">{detail}</div></Box>)}
          </Box>
          <Card><CardContent><Box className="section-title"><Typography variant="h6">Work requiring attention</Typography><Button size="small" onClick={() => setView('tickets')}>View all tickets</Button></Box>
            {shown.filter(ticket => ticket.status !== 'DONE').slice(0, 5).map(ticket => <Box className="data-row" key={ticket.id}><Box><Typography variant="body2" sx={{ fontWeight: 650 }}>{ticket.title}</Typography><Typography variant="caption" color="text.secondary">{ticket.id} · {ticket.severity}</Typography></Box><span className={`status-tag ${ticket.status === 'BLOCKED' ? 'blocked' : ''}`}>{ticket.status.replaceAll('_', ' ')}</span></Box>)}
            {!shown.some(ticket => ticket.status !== 'DONE') && <Typography color="text.secondary">No open tickets for this project.</Typography>}
          </CardContent></Card>
          {draft && <Card><CardContent><Stack spacing={2}><Typography variant="h6">Today's check-in</Typography><TextField label="Summary" value={draftText} onChange={event => setDraftText(event.target.value)} multiline minRows={3} /><Box><Button variant="contained" disabled={busy || !draftText.trim()} onClick={() => submitDailyCheckin(draft)}>Submit check-in</Button></Box></Stack></CardContent></Card>}
          {latestReport && <Card><CardContent><Typography variant="h6" sx={{ mb: 2 }}>Latest report · version {latestReport.version}</Typography><Box className="metric-grid">{[['Check-in', latestReport.facts.checkinState], ['Open', latestReport.facts.openTicketIds.length], ['Blocked', latestReport.facts.blockedTicketIds.length], ['Completed', latestReport.facts.completedTodayIds.length]].map(([label, value]) => <Box className="metric-card" key={label}><div className="metric-label">{label}</div><div className="metric-value">{value}</div></Box>)}</Box></CardContent></Card>}
          {session.role !== 'CONTRIBUTOR' && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}><Button variant="outlined" disabled={busy} onClick={() => runDailyJob('DAILY_CHECKIN')}>Run check-in job</Button><Button variant="outlined" disabled={busy} onClick={() => runDailyJob('DAILY_REPORT')}>Run report job</Button></Stack>}
        </Stack>}

        {view === 'daily' && <Stack spacing={3}>
          {draft ? <Card><CardContent><Stack spacing={2}>
            <Box><Typography variant="h6">Today's draft check-in</Typography><Typography variant="body2" color="text.secondary">Review your work and add context before submitting.</Typography></Box>
            <TextField label="Work summary" value={draftText} onChange={event => setDraftText(event.target.value)} multiline minRows={3} />
            <TextField label="Non-ticket work" value={draftNonTicket} onChange={event => setDraftNonTicket(event.target.value)} multiline minRows={2} />
            <TextField label="Tomorrow's plan" value={draftTomorrow} onChange={event => setDraftTomorrow(event.target.value)} multiline minRows={2} />
            <TextField label="Blockers" value={draftBlocker} onChange={event => setDraftBlocker(event.target.value)} multiline minRows={2} />
            <Box><Button variant="contained" disabled={busy || !draftText.trim()} onClick={() => submitDailyCheckin(draft)}>Submit check-in</Button></Box>
          </Stack></CardContent></Card> : <Card><CardContent><Typography variant="h6">Today's check-in</Typography><Typography color="text.secondary">{checkins.some(item => item.local_date === dashboard?.localDate && item.state === 'SUBMITTED') ? 'Submitted for today.' : 'No draft is available for today.'}</Typography></CardContent></Card>}
          <Card><CardContent><Typography variant="h6" sx={{ mb: 2 }}>Check-in history</Typography>{[...checkins].reverse().map(item => <Box className="data-row" key={item.id}><Box><Typography variant="body2" sx={{ fontWeight: 650 }}>{item.local_date}</Typography><Typography variant="body2" color="text.secondary">{item.summary}</Typography></Box><span className="status-tag">{item.state}</span></Box>)}{checkins.length === 0 && <Typography color="text.secondary">No check-ins yet.</Typography>}</CardContent></Card>
          <Card><CardContent><Typography variant="h6" sx={{ mb: 2 }}>Reports</Typography>{[...reports].reverse().map(item => <Box className="data-row" key={item.id}><Box><Typography variant="body2" sx={{ fontWeight: 650 }}>{item.local_date} / version {item.version}</Typography><Typography variant="caption" color="text.secondary">{item.facts.openTicketIds.length} open · {item.facts.blockedTicketIds.length} blocked · {item.facts.completedTodayIds.length} completed today</Typography></Box><Button size="small" onClick={() => { setView('tickets'); setTicketSearch(''); }}>View tickets</Button></Box>)}{reports.length === 0 && <Typography color="text.secondary">No reports yet.</Typography>}</CardContent></Card>
          {session.role !== 'CONTRIBUTOR' && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}><Button variant="outlined" disabled={busy || !dashboard} onClick={() => runDailyJob('DAILY_CHECKIN')}>Generate check-ins</Button><Button variant="outlined" disabled={busy || !dashboard} onClick={() => runDailyJob('DAILY_REPORT')}>Generate reports</Button></Stack>}
        </Stack>}

        {view === 'board' && <Stack spacing={2}>
          {selected?.provider === 'SIMULATED' && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
            <Button variant="outlined" disabled={busy} onClick={refreshProviderTickets}>Sync now (simulated)</Button>
            {(session.role === 'ADMIN' || selected.projectRole === 'MANAGER') && <Button variant="outlined" disabled={busy} onClick={syncProject}>Send ticket changes</Button>}
          </Stack>}
          <Box className="board-grid">{[
            { title: 'To do', statuses: ['TODO', 'OPEN', 'BACKLOG', ...shown.map(ticket => ticket.status).filter(status => !['TODO', 'OPEN', 'BACKLOG', 'IN_PROGRESS', 'HOLD', 'BLOCKED', 'DONE'].includes(status))] },
            { title: 'In progress', statuses: ['IN_PROGRESS', 'HOLD'] },
            { title: 'Blocked', statuses: ['BLOCKED'] },
            { title: 'Done', statuses: ['DONE'] },
          ].map(column => {
            const rows = shown.filter(ticket => column.statuses.includes(ticket.status));
            return <Box className="board-column" key={column.title}><div className="board-column-header"><span>{column.title}</span><span>{rows.length}</span></div>{rows.map(ticket => <button className="board-ticket" key={ticket.id} onClick={() => navigate(`/tickets/${ticket.id}`)}><div className="board-ticket-title">{ticket.title}</div><div className="board-ticket-meta"><span>{ticket.id}</span><span>{ticket.severity}</span></div></button>)}{rows.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ p: 1 }}>No tickets</Typography>}</Box>;
          })}</Box>
        </Stack>}

        {view === 'tickets' && !detailTicketId && <Stack spacing={2}>
          {selected && ['MANUAL', 'GITHUB'].includes(selected.provider.toUpperCase()) && <Card><CardContent><Stack spacing={1.5}><Typography variant="h6">Create {selected.provider.toUpperCase() === 'GITHUB' ? 'GitHub issue' : 'ticket'}</Typography><TextField size="small" label="Ticket title" value={title} onChange={event => { setTitle(event.target.value); setGithubCreationKey(crypto.randomUUID()); }} fullWidth />{selected.provider.toUpperCase() === 'GITHUB' && <TextField size="small" label="Description" value={githubDescription} onChange={event => { setGithubDescription(event.target.value); setGithubCreationKey(crypto.randomUUID()); }} multiline minRows={2} /> }<Box><Button variant="contained" onClick={addTicket} disabled={busy || !title.trim()}>Create</Button></Box></Stack></CardContent></Card>}
          <TextField size="small" label="Search tickets" value={ticketSearch} onChange={event => setTicketSearch(event.target.value)} sx={{ maxWidth: 440, bgcolor: '#fff' }} />
          <Card><CardContent><Box className="section-title"><Typography variant="h6">All tickets</Typography><Typography variant="body2" color="text.secondary">{filteredTickets.length} results</Typography></Box>{filteredTickets.map(ticket => <Box className="data-row" key={ticket.id}><Box><Button sx={{ px: 0, justifyContent: 'start', textAlign: 'left' }} onClick={() => navigate(`/tickets/${ticket.id}`)}>{ticket.title}</Button>{(selected?.projectRole === 'MANAGER' || ticket.assigneeIds.includes(session.employeeId) || ticket.createdBy === session.employeeId) && <Button size="small" onClick={() => setOpenTicketId(openTicketId === ticket.id ? '' : ticket.id)}>Quick edit</Button>}<Typography variant="caption" color="text.secondary" display="block">{ticket.id} · {ticket.severity}</Typography></Box><span className={`status-tag ${ticket.status === 'DONE' ? 'done' : ticket.status === 'BLOCKED' ? 'blocked' : ''}`}>{ticket.status.replaceAll('_', ' ')}</span></Box>)}{filteredTickets.length === 0 && <Typography color="text.secondary">No tickets match this search.</Typography>}</CardContent></Card>
          {openTicketId && shown.filter(ticket => ticket.id === openTicketId).map(ticketCard)}
        </Stack>}
        {view === 'tickets' && detailTicketId && <LiveTicketDetail ticketId={detailTicketId} employees={employees} tickets={shown} employeeId={session.employeeId} canManage={selected?.projectRole === 'MANAGER' || session.role === 'ADMIN'} onBack={() => setView('tickets')} onLoadedProject={setProjectId} onChanged={async () => { await refresh(); if (projectId) await refreshProject(projectId); }} />}

        {view === 'sprints' && selected && <LiveSprints key={`sprints-${session.organisationId}-${projectId}`} projectId={projectId} provider={selected.provider} tickets={shown} employees={employees} canManage={selected.projectRole === 'MANAGER' || session.role === 'ADMIN'} employeeId={session.employeeId} />}
        {view === 'retros' && <LiveHistory key={`retros-${session.organisationId}`} employeeId={session.employeeId} mode="retros" />}
        {view === 'reviews' && <LiveReviews key={`reviews-${session.organisationId}`} employeeId={session.employeeId} role={session.role} employees={employees} />}
        {view === 'leave' && <LiveLeave key={`leave-${session.organisationId}`} employeeId={session.employeeId} />}
        {view === 'history' && <LiveHistory key={`history-${session.organisationId}`} employeeId={session.employeeId} mode="work" />}
        {view === 'notifications' && <LiveNotifications onOpenReference={reference => { if (tickets.some(ticket => ticket.id === reference)) navigate(`/tickets/${reference}`); else setView('daily'); }} />}

        {view === 'assistant' && <Card><CardContent><Stack spacing={2}>
          <Box><Typography variant="h6">Workspace assistant</Typography><Typography variant="body2" color="text.secondary">Ask about blocked tickets, completions, tasks, and sprint status.</Typography></Box>
          <TextField label="Your question" value={question} onChange={event => setQuestion(event.target.value)} multiline minRows={2} /><Box><Button variant="contained" disabled={busy || !question.trim()} onClick={askAssistant}>Ask assistant</Button></Box>
          {reply && <Box sx={{ bgcolor: '#f2f6f5', p: 2, border: 1, borderColor: 'divider' }}><Typography>{reply.answer}</Typography><Typography variant="caption" color="text.secondary">Sources: {reply.citations.map(source => `${source.type} ${source.id}`).join(', ') || 'none'} · {reply.mode}</Typography></Box>}
          {selected?.provider === 'MANUAL' && <Stack spacing={2} sx={{ borderTop: 1, borderColor: 'divider', pt: 3 }}>
            <Typography variant="subtitle1">Propose a ticket action</Typography>
            <TextField select label="Ticket" value={actionTicketId} onChange={event => { setActionTicketId(event.target.value); setActionProposal(null); }}><MenuItem value="">Select ticket</MenuItem>{shown.map(item => <MenuItem key={item.id} value={item.id}>{item.title} · v{item.version}</MenuItem>)}</TextField>
            <TextField select label="Proposed status" value={actionStatus} onChange={event => { setActionStatus(event.target.value); setActionProposal(null); }}>{['TODO', 'IN_PROGRESS', 'BLOCKED', 'DONE', 'HOLD'].map(value => <MenuItem key={value} value={value}>{value.replaceAll('_', ' ')}</MenuItem>)}</TextField>
            {actionStatus === 'BLOCKED' && <TextField label="Blocker explanation" value={actionBlocker} onChange={event => setActionBlocker(event.target.value)} />}
            <Box><Button variant="outlined" disabled={busy || !actionTicketId || (actionStatus === 'BLOCKED' && !actionBlocker.trim())} onClick={proposeAction}>Review action</Button></Box>
            {actionProposal && <Alert severity="info"><Stack spacing={1}><Typography>Ticket {actionProposal.ticket_id} · version {actionProposal.expected_version}: {actionProposal.current_status} to {actionProposal.changes.canonical_status}. {actionProposal.consequence}</Typography>{actionProposal.changes.blocker_reason && <Typography>Blocker: {actionProposal.changes.blocker_reason}</Typography>}<Stack direction="row" spacing={1}><Button size="small" disabled={busy} onClick={() => decideAction('confirm')}>Confirm change</Button><Button size="small" disabled={busy} onClick={() => decideAction('dismiss')}>Dismiss</Button></Stack></Stack></Alert>}
          </Stack>}
        </Stack></CardContent></Card>}

        {(view === 'admin' || view === 'directory') && session.role === 'ADMIN' && <Stack spacing={3}>
          {view === 'directory' && <TextField size="small" label="Search people" value={directorySearch} onChange={event => setDirectorySearch(event.target.value)} sx={{ maxWidth: 440, bgcolor: '#fff' }} />}
          {view === 'directory' && <Card><CardContent><Typography variant="h6" sx={{ mb: 2 }}>People</Typography>{employees.filter(item => `${item.name} ${item.email} ${item.role || ''} ${item.status}`.toLowerCase().includes(directorySearch.toLowerCase())).map(item => <Box className="data-row" key={item.id}><Box><Typography variant="body2" sx={{ fontWeight: 650 }}>{item.name}</Typography><Typography variant="caption" color="text.secondary">{item.email} / {item.role || 'No active role'}</Typography></Box><span className="status-tag">{item.pendingInvite ? 'INVITED' : item.status}</span></Box>)}{employees.length === 0 && <Typography color="text.secondary">No people in this organisation yet.</Typography>}</CardContent></Card>}
          {view === 'directory' && <Card><CardContent><Stack spacing={2}>
            <Box><Typography variant="h6">Add person</Typography><Typography variant="body2" color="text.secondary">Create a directory entry and issue a local invitation.</Typography></Box>
            <Stack direction={{ xs: 'column', md: 'row' }} spacing={2}>
              <TextField label="Full name" value={personName} onChange={event => setPersonName(event.target.value)} fullWidth />
              <TextField label="Work email" type="email" value={personEmail} onChange={event => setPersonEmail(event.target.value)} fullWidth />
              <TextField select label="Role" value={personRole} onChange={event => setPersonRole(event.target.value)} sx={{ minWidth: 170 }}>
                {['CONTRIBUTOR', 'MANAGER', 'ADMIN'].map(role => <MenuItem key={role} value={role}>{role}</MenuItem>)}
              </TextField>
            </Stack>
            <Box><Button variant="contained" disabled={busy || !personName.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(personEmail.trim())} onClick={addPerson}>Add and invite</Button></Box>
          </Stack></CardContent></Card>}
          {view === 'admin' && <Card><CardContent><Stack spacing={2}>
            <Box><Typography variant="h6">Integrations</Typography><Typography variant="body2" color="text.secondary">This demo supports seeded simulated connections. Adding live GitHub, Jira, or Azure DevOps connections is not supported by the current backend.</Typography></Box>
            {integrations.map(connection => <Box className="data-row" key={connection.id}>
              <Box><Typography variant="body2" sx={{ fontWeight: 650 }}>{connection.id}</Typography><Typography variant="caption" color="text.secondary">{connection.mode} / {connection.projectIds.map(id => projects.find(project => project.id === id)?.name || id).join(', ')}</Typography></Box>
              <Button size="small" variant="outlined" disabled={busy} onClick={() => syncIntegration(connection.id)}>Sync</Button>
            </Box>)}
            {integrations.length === 0 && <Typography variant="body2" color="text.secondary">No simulated connections are available for this organisation.</Typography>}
          </Stack></CardContent></Card>}
          {view === 'admin' && session.memberships.length > 1 && <Card><CardContent><Typography variant="h6" sx={{ mb: 2 }}>Organisation</Typography><TextField select label="Active organisation" value={session.organisationId} onChange={event => switchOrganisation(event.target.value)} sx={{ minWidth: 280 }}>{session.memberships.map(item => <MenuItem key={item.organisationId} value={item.organisationId}>{item.organisationId} · {item.role}</MenuItem>)}</TextField></CardContent></Card>}
          {view === 'directory' && <TextField select size="small" label="Invitation role" value={inviteRole} onChange={event => setInviteRole(event.target.value)} sx={{ maxWidth: 220, bgcolor: '#fff' }}>{['CONTRIBUTOR', 'MANAGER', 'ADMIN'].map(role => <MenuItem key={role} value={role}>{role}</MenuItem>)}</TextField>}
          {view === 'directory' && <Card><CardContent><Typography variant="h6" sx={{ mb: 2 }}>Directory invitations</Typography>{employees.filter(item => item.status === 'NOT_INVITED' && !item.pendingInvite).map(item => <Box className="data-row" key={item.id}><Box><Typography variant="body2" sx={{ fontWeight: 650 }}>{item.name}</Typography><Typography variant="caption" color="text.secondary">{item.email}</Typography></Box><Button size="small" variant="outlined" disabled={busy} onClick={() => issueInvite(item.id, inviteRole)}>Issue invite</Button></Box>)}{!employees.some(item => item.status === 'NOT_INVITED' && !item.pendingInvite) && <Typography color="text.secondary">No pending invitations.</Typography>}{issuedToken && <Alert severity="info" sx={{ mt: 2 }}>Single-use demo token: {issuedToken}</Alert>}</CardContent></Card>}
          {view === 'admin' && <Card><CardContent><Stack spacing={2}><Box><Typography variant="h6">Create manual project</Typography><Typography variant="body2" color="text.secondary">Add a project with a work calendar and an optional team.</Typography></Box><TextField label="Project name" value={newProjectName} onChange={event => setNewProjectName(event.target.value)} /><Stack direction={{ xs: 'column', md: 'row' }} spacing={2}><TextField label="IANA timezone" value={newProjectTimezone} onChange={event => setNewProjectTimezone(event.target.value)} fullWidth /><TextField select label="Work calendar" value={newProjectCalendar} onChange={event => setNewProjectCalendar(event.target.value)} fullWidth>{calendars.map(item => <MenuItem key={item.id} value={item.id}>{item.name} · {item.timezone}</MenuItem>)}</TextField></Stack><Stack direction={{ xs: 'column', md: 'row' }} spacing={2}><TextField select label="Primary manager" value={newProjectManager} onChange={event => setNewProjectManager(event.target.value)} fullWidth><MenuItem value="">No manager</MenuItem>{employees.filter(item => item.status === 'ACTIVE' && ['ADMIN', 'MANAGER'].includes(item.role || '') && item.id !== session.employeeId).map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField><TextField select label="Project member" value={newProjectMember} onChange={event => setNewProjectMember(event.target.value)} fullWidth><MenuItem value="">No member yet</MenuItem>{employees.filter(item => item.id !== newProjectManager).map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField></Stack><Box><Button variant="contained" disabled={busy || !newProjectName.trim() || !newProjectCalendar || !newProjectTimezone.trim()} onClick={createProject}>Create project</Button></Box></Stack></CardContent></Card>}
        </Stack>}
      </Box>
    </Box>
  </Box>;
}
