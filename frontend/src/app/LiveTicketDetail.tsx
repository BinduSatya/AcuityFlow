import { Alert, Box, Button, Card, CardContent, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { api } from '../api/client';

type Ticket = { id: string; projectId: string; sprintId: string | null; title: string; description: string | null; status: string; severity: string | null; assigneeIds: string[]; createdBy: string | null; version: number; sourceUrl: string | null; sync: string };
type Comment = { id: string; body: string; authorEmployeeId: string };
type Dependency = { id: string; to_ticket_id: string };
type Worklog = { id: string; employee_id: string; work_date: string; minutes: number; note: string };
type Employee = { id: string; name: string };

export default function LiveTicketDetail({ ticketId, employees, tickets, employeeId, canManage, onBack, onChanged, onLoadedProject }: { ticketId: string; employees: Employee[]; tickets: { id: string; title: string }[]; employeeId: string; canManage: boolean; onBack: () => void; onChanged: () => Promise<void>; onLoadedProject: (projectId: string) => void }) {
  const [ticket, setTicket] = useState<Ticket | null>(null);
  const [comments, setComments] = useState<Comment[]>([]);
  const [dependencies, setDependencies] = useState<Dependency[]>([]);
  const [worklogs, setWorklogs] = useState<Worklog[]>([]);
  const [status, setStatus] = useState('');
  const [blocker, setBlocker] = useState('');
  const [comment, setComment] = useState('');
  const [assigneeId, setAssigneeId] = useState('');
  const [blockedById, setBlockedById] = useState('');
  const [minutes, setMinutes] = useState('');
  const [workDate, setWorkDate] = useState(new Date().toISOString().slice(0, 10));
  const [workNote, setWorkNote] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  async function load() {
    const detail = await api<Ticket>(`/tickets/${ticketId}`);
    const [commentRows, dependencyRows, logRows] = await Promise.all([
      detail.sync === 'LOCAL' ? api<Comment[]>(`/tickets/${ticketId}/comments`) : Promise.resolve([]),
      detail.sync === 'LOCAL' ? api<Dependency[]>(`/tickets/${ticketId}/dependencies`) : Promise.resolve([]),
      api<Worklog[]>(`/worklogs?ticket_id=${encodeURIComponent(ticketId)}`),
    ]);
    setTicket(detail); setComments(commentRows); setDependencies(dependencyRows); setWorklogs(logRows); onLoadedProject(detail.projectId);
    setStatus(detail.status); setAssigneeId(detail.assigneeIds[0] || '');
  }
  useEffect(() => { setError(''); setTicket(null); load().catch(error => setError(error instanceof Error ? error.message : 'Could not load ticket')); }, [ticketId]);
  async function change(action: () => Promise<unknown>, success: string) {
    setBusy(true); setError(''); setNotice('');
    try { await action(); await load(); await onChanged(); setNotice(success); }
    catch (error) { setError(error instanceof Error ? error.message : 'Request failed'); }
    finally { setBusy(false); }
  }
  if (!ticket) return <Card><CardContent>{error ? <Alert severity="error">{error}</Alert> : <Typography color="text.secondary">Loading ticket...</Typography>}<Button onClick={onBack} sx={{ mt: 2 }}>Back to tickets</Button></CardContent></Card>;
  return <Stack spacing={2}>
    <Box><Button onClick={onBack} sx={{ px: 0 }}>Back to tickets</Button></Box>
    {error && <Alert severity="error">{error}</Alert>}{notice && <Alert severity="success">{notice}</Alert>}
    <Card><CardContent><Stack spacing={2}>
      <Box><Typography variant="caption" color="text.secondary">{ticket.id} / {ticket.sync} / version {ticket.version}</Typography><Typography variant="h5">{ticket.title}</Typography></Box>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={3}><Typography variant="body2">Status: <strong>{ticket.status.replaceAll('_', ' ')}</strong></Typography><Typography variant="body2">Severity: <strong>{ticket.severity || 'Unknown'}</strong></Typography><Typography variant="body2">Sprint: <strong>{ticket.sprintId || 'Backlog'}</strong></Typography></Stack>
      <Typography variant="body2" color="text.secondary">{ticket.description || 'No description provided.'}</Typography>
      {ticket.sourceUrl && <Button component="a" href={ticket.sourceUrl} target="_blank" rel="noopener noreferrer" variant="outlined" sx={{ alignSelf: 'start' }}>Open source issue</Button>}
      <Typography variant="body2">Assignees: {ticket.assigneeIds.map(id => employees.find(row => row.id === id)?.name || id).join(', ') || 'Unassigned'}</Typography>
      {(canManage || ticket.assigneeIds.includes(employeeId) || ticket.createdBy === employeeId) && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}><TextField select size="small" label="Status" value={status} onChange={event => setStatus(event.target.value)} sx={{ minWidth: 200 }}>{['BACKLOG', 'TODO', 'IN_PROGRESS', 'BLOCKED', 'DONE', 'HOLD'].map(value => <MenuItem key={value} value={value}>{value.replaceAll('_', ' ')}</MenuItem>)}</TextField>{status === 'BLOCKED' && <TextField size="small" label="Blocker explanation" value={blocker} onChange={event => setBlocker(event.target.value)} fullWidth />}<Button variant="contained" disabled={busy || status === ticket.status || (status === 'BLOCKED' && !blocker.trim())} onClick={() => change(() => api(`/tickets/${ticket.id}`, { method: 'PATCH', body: JSON.stringify({ version: ticket.version, status, ...(status === 'BLOCKED' ? { blocker_reason: blocker.trim() } : {}) }) }), ticket.sync === 'SIMULATED' ? 'Write queued for simulated sync.' : 'Status saved.')}>Save status</Button></Stack>}
      {canManage && ticket.sync === 'LOCAL' && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}><TextField select size="small" label="Assignee" value={assigneeId} onChange={event => setAssigneeId(event.target.value)} sx={{ minWidth: 220 }}><MenuItem value="">Unassigned</MenuItem>{employees.map(employee => <MenuItem key={employee.id} value={employee.id}>{employee.name}</MenuItem>)}</TextField><Button variant="outlined" disabled={busy} onClick={() => change(() => api(`/tickets/${ticket.id}/assignees`, { method: 'PUT', body: JSON.stringify({ version: ticket.version, employee_ids: assigneeId ? [assigneeId] : [] }) }), 'Assignee saved.')}>Save assignee</Button></Stack>}
    </Stack></CardContent></Card>
    {ticket.sync === 'LOCAL' && <><Card><CardContent><Stack spacing={2}><Typography variant="h6">Comments</Typography>{comments.map(item => <Box className="data-row" key={item.id}><Box><Typography variant="caption" color="text.secondary">{employees.find(row => row.id === item.authorEmployeeId)?.name || item.authorEmployeeId}</Typography><Typography variant="body2">{item.body}</Typography></Box></Box>)}{comments.length === 0 && <Typography color="text.secondary">No comments yet.</Typography>}<Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}><TextField size="small" label="Add comment" value={comment} onChange={event => setComment(event.target.value)} fullWidth /><Button variant="outlined" disabled={busy || !comment.trim()} onClick={() => change(async () => { await api(`/tickets/${ticket.id}/comments`, { method: 'POST', body: JSON.stringify({ body: comment.trim() }) }); setComment(''); }, 'Comment added.')}>Comment</Button></Stack></Stack></CardContent></Card>
    <Card><CardContent><Stack spacing={2}><Typography variant="h6">Dependencies</Typography>{dependencies.map(item => <Box className="data-row" key={item.id}><Typography variant="body2">Blocked by {tickets.find(row => row.id === item.to_ticket_id)?.title || item.to_ticket_id}</Typography>{canManage && <Button size="small" disabled={busy} onClick={() => change(() => api(`/tickets/${ticket.id}/dependencies/${item.id}`, { method: 'DELETE', body: JSON.stringify({ version: ticket.version }) }), 'Dependency removed.')}>Remove</Button>}</Box>)}{dependencies.length === 0 && <Typography color="text.secondary">No dependencies recorded.</Typography>}{canManage && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}><TextField select size="small" label="Blocked by" value={blockedById} onChange={event => setBlockedById(event.target.value)} sx={{ minWidth: 240 }}><MenuItem value="">Select ticket</MenuItem>{tickets.filter(item => item.id !== ticket.id && !dependencies.some(dep => dep.to_ticket_id === item.id)).map(item => <MenuItem key={item.id} value={item.id}>{item.title}</MenuItem>)}</TextField><Button variant="outlined" disabled={busy || !blockedById} onClick={() => change(async () => { await api(`/tickets/${ticket.id}/dependencies`, { method: 'POST', body: JSON.stringify({ version: ticket.version, blocked_by_id: blockedById }) }); setBlockedById(''); }, 'Dependency added.')}>Add dependency</Button></Stack>}</Stack></CardContent></Card>
    </>}
    <Card><CardContent><Stack spacing={2}><Typography variant="h6">Worklogs</Typography>{worklogs.map(item => <Box className="data-row" key={item.id}><Box><Typography variant="body2">{item.work_date} / {item.minutes} minutes / {employees.find(row => row.id === item.employee_id)?.name || item.employee_id}</Typography><Typography variant="caption" color="text.secondary">{item.note}</Typography></Box></Box>)}{worklogs.length === 0 && <Typography color="text.secondary">No worklogs recorded.</Typography>}<Stack direction={{ xs: 'column', md: 'row' }} spacing={1}><TextField size="small" type="date" label="Work date" value={workDate} onChange={event => setWorkDate(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} /><TextField size="small" type="number" label="Minutes" value={minutes} onChange={event => setMinutes(event.target.value)} slotProps={{ htmlInput: { min: 1, max: 1440 } }} /><TextField size="small" label="Note" value={workNote} onChange={event => setWorkNote(event.target.value)} fullWidth /><Button variant="outlined" disabled={busy || !workDate || !minutes || Number(minutes) < 1 || Number(minutes) > 1440} onClick={() => change(async () => { await api('/worklogs', { method: 'POST', body: JSON.stringify({ ticket_id: ticket.id, work_date: workDate, minutes: Number(minutes), note: workNote }) }); setMinutes(''); setWorkNote(''); }, 'Worklog added.')}>Log work</Button></Stack></Stack></CardContent></Card>
  </Stack>;
}
