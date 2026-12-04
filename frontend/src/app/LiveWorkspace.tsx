import { Alert, Box, Button, Card, CardContent, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { api } from '../api/client';
import LiveReviews from './LiveReviews';
import LiveHistory from './LiveHistory';
import LiveLeave from './LiveLeave';
import LiveSprints from './LiveSprints';
import LiveInbox from './LiveInbox';

type Session = { employeeId: string; name: string; role: string; organisationId: string; memberships: { organisationId: string; role: string }[] };
type Project = { id: string; name: string; provider: string; projectRole: 'MANAGER' | 'CONTRIBUTOR' };
type Ticket = { id: string; projectId: string; title: string; status: string; severity: string; version: number; assigneeIds: string[] };
type Mutation = Ticket | { status: 'PENDING_SIMULATED_SYNC'; commandId: string; ticket: Ticket };
type Integration = { id: string; projectIds: string[]; mode: string };
type Employee = { id: string; name: string; email: string; status: string; role: string | null };
type WorkCalendar = { id: string; name: string; timezone: string };
type Dashboard = { localDate: string; ticketCount: number; openCount: number; completedTodayCount: number; ageingTicketIds: string[]; activeSprint: { completionPct: number | null } | null };
type Checkin = { id: string; state: string; summary: string; version: number; local_date: string };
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
  const [session, setSession] = useState<Session | null>(null);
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
  const [blockerNotes, setBlockerNotes] = useState('');
  const [nonTicketNotes, setNonTicketNotes] = useState('');
  const [tomorrowPlan, setTomorrowPlan] = useState('');
  const [inboxRevision, setInboxRevision] = useState(0);
  const [question, setQuestion] = useState('');
  const [reply, setReply] = useState<AssistantReply | null>(null);
  const [actionTicketId, setActionTicketId] = useState('');
  const [actionStatus, setActionStatus] = useState('DONE');
  const [actionBlocker, setActionBlocker] = useState('');
  const [actionProposal, setActionProposal] = useState<ActionProposal | null>(null);
  const [conversationId, setConversationId] = useState('');
  const [title, setTitle] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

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
    setDraftText(ownCheckins.find(item => item.state === 'DRAFT' && item.local_date === summary.localDate)?.summary || '');
  }

  useEffect(() => {
    if (!session || !projectId) return;
    setBlockerNotes(''); setNonTicketNotes(''); setTomorrowPlan('');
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
    }).catch(error => { if (active && (error as { status?: number })?.status !== 401) setError(message(error)); });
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

  async function issueInvite(employeeId: string) {
    setBusy(true); setError('');
    try {
      const invitation = await api<{ demoToken: string }>('/invitations', { method: 'POST', body: JSON.stringify({ employee_id: employeeId, role: 'CONTRIBUTOR' }) });
      setIssuedToken(invitation.demoToken);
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
      await api<Ticket>('/tickets', { method: 'POST', body: JSON.stringify({ project_id: projectId, title: title.trim() }) });
      setTitle(''); await refresh();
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
      setInboxRevision(revision => revision + 1);
      setNotice(`${jobType === 'DAILY_CHECKIN' ? 'Check-in' : 'Report'} job ${result.deduplicated ? 'already ran' : `created ${result.created} record(s)`}. Local delivery only.`);
      await refreshProject(projectId);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function submitDailyCheckin(checkin: Checkin) {
    setBusy(true); setError('');
    try {
      await api<Checkin>(`/checkins/${checkin.id}/submit`, { method: 'POST', body: JSON.stringify({ version: checkin.version, summary: draftText, blocker_notes: blockerNotes.trim() || null, non_ticket_notes: nonTicketNotes.trim(), tomorrow_plan: tomorrowPlan.trim() }) });
      setInboxRevision(revision => revision + 1);
      setBlockerNotes(''); setNonTicketNotes(''); setTomorrowPlan('');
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
  const canManageProject = session?.role === 'ADMIN' || selected?.projectRole === 'MANAGER';
  const editableTickets = shown.filter(ticket => canManageProject || ticket.assigneeIds.includes(session?.employeeId ?? ''));
  const draft = checkins.find(item => item.state === 'DRAFT' && item.local_date === dashboard?.localDate);
  const latestReport = reports.at(-1);
  return <Box component="main" sx={{ maxWidth: 900, mx: 'auto', my: 5, px: 2 }}>
    <Stack direction="row" justifyContent="space-between" alignItems="center" mb={3}>
      <Typography component="h1" variant="h4">AcuityFlow live workspace</Typography>
      {session && <Button onClick={signOut} disabled={busy}>Sign out</Button>}
    </Stack>
    {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
    {notice && <Alert severity="info" sx={{ mb: 2 }}>{notice}</Alert>}
    {!session ? <><Card><CardContent><Stack spacing={2}>
      <Typography variant="h6">Sign in to the local demo backend</Typography>
      <TextField label="Email" value={email} onChange={event => setEmail(event.target.value)} autoComplete="username" />
      <TextField label="Password" type="password" value={password} onChange={event => setPassword(event.target.value)} autoComplete="current-password" />
      <Button variant="contained" onClick={signIn} disabled={busy || !email.trim() || !password}>Sign in</Button>
    </Stack></CardContent></Card><Card sx={{ mt: 2 }}><CardContent><Stack spacing={2}>
      <Typography variant="h6">Accept a local invitation</Typography>
      <TextField label="Invitation token" value={inviteToken} onChange={event => setInviteToken(event.target.value)} />
      <TextField label="Invited email" value={inviteEmail} onChange={event => setInviteEmail(event.target.value)} />
      <TextField label="New password" type="password" value={invitePassword} onChange={event => setInvitePassword(event.target.value)} />
      <Button variant="outlined" disabled={busy || !inviteToken || !inviteEmail || invitePassword.length < 12} onClick={acceptInvite}>Accept invitation</Button>
    </Stack></CardContent></Card><Card sx={{ mt: 2 }}><CardContent><Stack spacing={2}>
      <Typography variant="h6">Local password reset</Typography>
      <TextField label="Account email" value={resetEmail} onChange={event => setResetEmail(event.target.value)} />
      <Button variant="outlined" disabled={busy || !resetEmail.trim()} onClick={requestReset}>Request local token</Button>
      <TextField label="Reset token" value={resetToken} onChange={event => setResetToken(event.target.value)} />
      <TextField label="New password" type="password" value={resetPassword} onChange={event => setResetPassword(event.target.value)} />
      <Button variant="outlined" disabled={busy || !resetToken || resetPassword.length < 12} onClick={completeReset}>Update password</Button>
    </Stack></CardContent></Card></> : <Stack spacing={3}>
      <Typography>Signed in as {session.name} ({session.role})</Typography>
      {session.memberships.length > 1 && <TextField select label="Organisation" value={session.organisationId} onChange={event => switchOrganisation(event.target.value)}>{session.memberships.map(item => <MenuItem key={item.organisationId} value={item.organisationId}>{item.organisationId} · {item.role}</MenuItem>)}</TextField>}
      {session.role === 'ADMIN' && <Card><CardContent><Stack spacing={1}>
        <Typography variant="h6">Directory invitations</Typography>
        {employees.filter(item => item.status === 'NOT_INVITED').map(item => <Stack key={item.id} direction="row" spacing={1} alignItems="center"><Typography>{item.name} · {item.email}</Typography><Button size="small" disabled={busy} onClick={() => issueInvite(item.id)}>Issue local invite</Button></Stack>)}
        {issuedToken && <Alert severity="info">Single-use demo token: {issuedToken}</Alert>}
      </Stack></CardContent></Card>}
      {session.role === 'ADMIN' && <Card><CardContent><Stack spacing={1}>
        <Typography variant="h6">Create manual project</Typography>
        <TextField label="Project name" value={newProjectName} onChange={event => setNewProjectName(event.target.value)} />
        <TextField label="IANA timezone" value={newProjectTimezone} onChange={event => setNewProjectTimezone(event.target.value)} />
        <TextField select label="Work calendar" value={newProjectCalendar} onChange={event => setNewProjectCalendar(event.target.value)}>{calendars.map(item => <MenuItem key={item.id} value={item.id}>{item.name} · {item.timezone}</MenuItem>)}</TextField>
        <TextField select label="Primary manager" value={newProjectManager} onChange={event => setNewProjectManager(event.target.value)}><MenuItem value="">No manager</MenuItem>{employees.filter(item => item.status === 'ACTIVE' && ['ADMIN', 'MANAGER'].includes(item.role || '') && item.id !== session.employeeId).map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField>
        <TextField select label="Project member" value={newProjectMember} onChange={event => setNewProjectMember(event.target.value)}><MenuItem value="">No member yet</MenuItem>{employees.filter(item => item.id !== newProjectManager).map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField>
        <Button variant="outlined" disabled={busy || !newProjectName.trim() || !newProjectCalendar || !newProjectTimezone.trim()} onClick={createProject}>Create project</Button>
      </Stack></CardContent></Card>}
      <TextField select label="Project" value={projectId} onChange={event => setProjectId(event.target.value)}>
        {projects.map(project => <MenuItem key={project.id} value={project.id}>{project.name} · {project.provider}</MenuItem>)}
      </TextField>
      {dashboard && <Card><CardContent>
        <Typography variant="h6">Project overview · {dashboard.localDate}</Typography>
        <Typography>{dashboard.ticketCount} tickets · {dashboard.openCount} open · {dashboard.completedTodayCount} completed today</Typography>
        <Typography>{dashboard.ageingTicketIds.length} open longer than 24 hours · Sprint completion {dashboard.activeSprint?.completionPct == null ? 'unavailable' : `${dashboard.activeSprint.completionPct.toFixed(1)}%`}</Typography>
      </CardContent></Card>}
      {(session.role === 'ADMIN' || selected?.projectRole === 'MANAGER') && dashboard && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
        <Button variant="outlined" disabled={busy} onClick={() => runDailyJob('DAILY_CHECKIN')}>Run local check-in job</Button>
        <Button variant="outlined" disabled={busy} onClick={() => runDailyJob('DAILY_REPORT')}>Run local report job</Button>
      </Stack>}
      {draft && <Card><CardContent><Stack spacing={2}>
        <Typography variant="h6">My draft check-in</Typography>
        <TextField label="Summary" value={draftText} onChange={event => setDraftText(event.target.value)} multiline minRows={3} />
        <TextField label="Blockers" value={blockerNotes} onChange={event => setBlockerNotes(event.target.value)} multiline />
        <TextField label="Non-ticket work" value={nonTicketNotes} onChange={event => setNonTicketNotes(event.target.value)} multiline />
        <TextField label="Tomorrow's plan" value={tomorrowPlan} onChange={event => setTomorrowPlan(event.target.value)} multiline />
        <Button variant="contained" disabled={busy || !draftText.trim()} onClick={() => submitDailyCheckin(draft)}>Submit check-in</Button>
      </Stack></CardContent></Card>}
      <LiveInbox key={`inbox-${session.organisationId}-${session.employeeId}`} revision={inboxRevision} projects={projects} />
      {latestReport && <Card><CardContent>
        <Typography variant="h6">My latest report · version {latestReport.version}</Typography>
        <Typography>Check-in: {latestReport.facts.checkinState}</Typography>
        <Typography>Open: {latestReport.facts.openTicketIds.join(', ') || 'none'}</Typography>
        <Typography>Blocked: {latestReport.facts.blockedTicketIds.join(', ') || 'none'}</Typography>
        <Typography>Completed today: {latestReport.facts.completedTodayIds.join(', ') || 'none'}</Typography>
      </CardContent></Card>}
      <Card><CardContent><Stack spacing={2}>
        <Typography variant="h6">Grounded local assistant</Typography>
        <TextField label="Ask about delivery risk, blocked tickets, today's completions or sprint status" value={question} onChange={event => setQuestion(event.target.value)} />
        <Button variant="outlined" disabled={busy || !question.trim()} onClick={askAssistant}>Ask</Button>
        {reply && <>
          <Typography>{reply.answer}</Typography>
          <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>
            {reply.citations.map(source => {
              const ticket = shown.find(item => item.id === source.id);
              return source.type === 'ticket' && ticket
                ? <Button key={source.id} size="small" href={`#ticket-${encodeURIComponent(source.id)}`}>{ticket.title}</Button>
                : <Typography key={`${source.type}-${source.id}`} variant="body2">{source.type} {source.id}</Typography>;
            })}
          </Stack>
        </>}
        {selected?.provider === 'MANUAL' && <Stack spacing={1} sx={{ borderTop: 1, borderColor: 'divider', pt: 2 }}>
          <Typography variant="subtitle1">Propose a manual ticket action</Typography>
          <TextField select label="Ticket" value={actionTicketId} onChange={event => { setActionTicketId(event.target.value); setActionProposal(null); }}><MenuItem value="">Select ticket</MenuItem>{editableTickets.map(item => <MenuItem key={item.id} value={item.id}>{item.title} · v{item.version}</MenuItem>)}</TextField>
          <TextField select label="Proposed status" value={actionStatus} onChange={event => { setActionStatus(event.target.value); setActionProposal(null); }}>{['TODO', 'IN_PROGRESS', 'BLOCKED', 'DONE', 'HOLD'].map(value => <MenuItem key={value} value={value}>{value}</MenuItem>)}</TextField>
          {actionStatus === 'BLOCKED' && <TextField label="Blocker explanation" value={actionBlocker} onChange={event => setActionBlocker(event.target.value)} />}
          <Button variant="outlined" disabled={busy || !actionTicketId || (actionStatus === 'BLOCKED' && !actionBlocker.trim())} onClick={proposeAction}>Review exact action</Button>
          {actionProposal && <Alert severity="info"><Stack spacing={1}><Typography>Ticket {actionProposal.ticket_id} · version {actionProposal.expected_version}: {actionProposal.current_status} → {actionProposal.changes.canonical_status} ({actionProposal.provider}). {actionProposal.consequence}</Typography>{actionProposal.changes.blocker_reason && <Typography>Blocker: {actionProposal.changes.blocker_reason}</Typography>}<Stack direction="row" spacing={1}><Button size="small" disabled={busy} onClick={() => decideAction('confirm')}>Confirm change</Button><Button size="small" disabled={busy} onClick={() => decideAction('dismiss')}>Dismiss</Button></Stack></Stack></Alert>}
        </Stack>}
      </Stack></CardContent></Card>
      <LiveReviews key={`reviews-${session.organisationId}`} employeeId={session.employeeId} role={session.role} employees={employees} />
      <LiveLeave key={`leave-${session.organisationId}`} employeeId={session.employeeId} role={session.role} />
      {selected && <LiveSprints key={`sprints-${session.organisationId}-${projectId}`} projectId={projectId} provider={selected.provider} tickets={shown} employees={employees} canManage={selected.projectRole === 'MANAGER' || session.role === 'ADMIN'} employeeId={session.employeeId} />}
      <LiveHistory key={`history-${session.organisationId}`} employeeId={session.employeeId} />
      {selected?.provider === 'SIMULATED' && session.role !== 'CONTRIBUTOR' && <Button variant="outlined" disabled={busy} onClick={syncProject}>Run simulated sync</Button>}
      {selected?.provider === 'MANUAL' && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
        <TextField label={session.role === 'CONTRIBUTOR' ? 'Add my work ticket' : 'New manual ticket'} value={title} onChange={event => setTitle(event.target.value)} fullWidth />
        <Button variant="contained" onClick={addTicket} disabled={busy || !title.trim()}>Create</Button>
      </Stack>}
      <Typography variant="h6">Tickets ({shown.length})</Typography>
      {shown.map(ticket => <Card key={ticket.id} id={`ticket-${ticket.id}`} tabIndex={-1}><CardContent>
        <Typography variant="subtitle1">{ticket.title}</Typography>
        <Typography variant="body2">{ticket.status} · {ticket.severity} · v{ticket.version}</Typography>
        {ticket.status !== 'DONE' && (canManageProject || ticket.assigneeIds.includes(session.employeeId)) && <Button size="small" disabled={busy} onClick={() => completeTicket(ticket)}>Mark done</Button>}
        {selected?.provider === 'MANUAL' && <ManualTicketControls ticket={ticket} tickets={shown} employees={employees} canManage={selected.projectRole === 'MANAGER' || session.role === 'ADMIN'} onChanged={async () => { await refresh(); await refreshProject(projectId); }} />}
      </CardContent></Card>)}
    </Stack>}
  </Box>;
}
