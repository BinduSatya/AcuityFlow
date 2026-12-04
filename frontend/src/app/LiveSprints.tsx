import { Alert, Box, Button, Card, CardContent, MenuItem, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { api } from '../api/client';

type Sprint = { id: string; project_id: string; name: string; start_date: string; end_date: string; state: string };
type Facts = { committedTickets: number; doneTickets: number; blockedTickets: number | null; remainingMinutes: number; burnedMinutes: number };
type Capacity = { employeeId: string; version: number; bandwidthPct: number; availableMinutes: number; approvedLeaveMinutes: number };
type BurndownPoint = { localDate: string; idealRemaining: number | null; actualRemaining: number; scopeAdded: number; closedCount: number; freshness: string; version: number; sourceEventIds: string[] };
type Ticket = { id: string; title: string };
type SprintTicket = { id: string; title: string; status: string; assigneeIds: string[]; remainingMinutes: number | null; remainingVersion: number };
type TeamRetro = { submittedEmployeeCount: number; responses: { id: string; employeeId: string | null; question: string; text: string }[] };
type Employee = { id: string; name: string };

function errorText(error: unknown) { return error instanceof Error ? error.message : 'Request failed'; }

export default function LiveSprints({ projectId, provider, tickets, employees, canManage, employeeId }: { projectId: string; provider: string; tickets: Ticket[]; employees: Employee[]; canManage: boolean; employeeId: string }) {
  const [sprints, setSprints] = useState<Sprint[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [facts, setFacts] = useState<Facts | null>(null);
  const [sprintTickets, setSprintTickets] = useState<SprintTicket[]>([]);
  const [remainingInputs, setRemainingInputs] = useState<Record<string, string>>({});
  const [teamRetro, setTeamRetro] = useState<TeamRetro | null>(null);
  const [capacities, setCapacities] = useState<Capacity[]>([]);
  const [burndownUnit, setBurndownUnit] = useState<'TICKETS' | 'HOURS'>('TICKETS');
  const [burndownPoints, setBurndownPoints] = useState<BurndownPoint[]>([]);
  const [selectedDay, setSelectedDay] = useState('');
  const [name, setName] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [releaseDate, setReleaseDate] = useState('');
  const [ticketId, setTicketId] = useState('');
  const [estimateHours, setEstimateHours] = useState('');
  const [capacityEmployeeId, setCapacityEmployeeId] = useState('');
  const [bandwidth, setBandwidth] = useState('100');
  const [closeReason, setCloseReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function reloadList() {
    const rows = (await api<Sprint[]>('/sprints')).filter(row => row.project_id === projectId);
    setSprints(rows);
    setSelectedId(current => rows.some(row => row.id === current) ? current : rows[0]?.id || '');
  }
  async function reloadDetail(id: string) {
    const [detail, capacityRows, chart, ticketRows, retro] = await Promise.all([
      api<{ sprint: Sprint; facts: Facts }>(`/sprints/${id}`),
      api<Capacity[]>(`/sprints/${id}/capacity`),
      api<{ points: BurndownPoint[] }>(`/sprints/${id}/burndown?unit=${burndownUnit}`),
      api<SprintTicket[]>(`/sprints/${id}/tickets`),
      canManage ? api<TeamRetro>(`/sprints/${id}/team-retro`) : Promise.resolve(null),
    ]);
    setFacts(detail.facts); setCapacities(capacityRows);
    setBurndownPoints(chart.points);
    setSprintTickets(ticketRows);
    setRemainingInputs(Object.fromEntries(ticketRows.map(row => [row.id, row.remainingMinutes == null ? '' : String(row.remainingMinutes)])));
    setTeamRetro(retro);
  }
  useEffect(() => { setSelectedId(''); setFacts(null); reloadList().catch(error => setError(errorText(error))); }, [projectId]);
  useEffect(() => { if (selectedId) reloadDetail(selectedId).catch(error => setError(errorText(error))); }, [selectedId]);
  useEffect(() => { if (selectedId) reloadDetail(selectedId).catch(error => setError(errorText(error))); }, [burndownUnit]);

  async function change(path: string, method: 'POST' | 'PUT', body?: object) {
    setBusy(true); setError('');
    try {
      await api(path, { method, ...(body ? { body: JSON.stringify(body) } : {}) });
      await reloadList(); if (selectedId) await reloadDetail(selectedId);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function create() {
    setBusy(true); setError('');
    try {
      const sprint = await api<Sprint>('/sprints', { method: 'POST', body: JSON.stringify({ project_id: projectId, name: name.trim(), start_date: startDate, end_date: endDate, release_date: releaseDate }) });
      setName(''); setSelectedId(sprint.id); await reloadList(); await reloadDetail(sprint.id);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  const selected = sprints.find(row => row.id === selectedId);
  const existingCapacity = capacities.find(row => row.employeeId === capacityEmployeeId);
  return <Card><CardContent><Stack spacing={2}>
    <Typography variant="h6">Sprints</Typography>
    {error && <Alert severity="error">{error}</Alert>}
    {sprints.length === 0 ? <Typography>No sprints existing.</Typography> : <TextField select label="Sprint" value={selectedId} onChange={event => setSelectedId(event.target.value)}>{sprints.map(row => <MenuItem key={row.id} value={row.id}>{row.name} · {row.start_date} to {row.end_date} · {row.state}</MenuItem>)}</TextField>}
    {selected && facts && <>
      <Typography>{facts.doneTickets} of {facts.committedTickets} tickets done · {facts.blockedTickets ?? 'unknown'} blocked · {facts.remainingMinutes} minutes remaining · {facts.burnedMinutes} minutes logged</Typography>
      {capacities.map(row => <Typography variant="body2" key={row.employeeId}>{employees.find(item => item.id === row.employeeId)?.name || row.employeeId}: {row.bandwidthPct}% bandwidth · {row.availableMinutes} available minutes · {row.approvedLeaveMinutes} approved leave minutes</Typography>)}
      {sprintTickets.map(row => <Stack key={row.id} direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems="center"><Typography variant="body2">{row.title}: {row.remainingMinutes ?? 'unknown'} minutes remaining</Typography>{selected.state === 'ACTIVE' && (canManage || row.assigneeIds.includes(employeeId)) && <><TextField size="small" type="number" label="Remaining minutes" value={remainingInputs[row.id] ?? ''} onChange={event => setRemainingInputs(current => ({ ...current, [row.id]: event.target.value }))} slotProps={{ htmlInput: { min: 0, step: 1 } }} /><Button size="small" disabled={busy || remainingInputs[row.id] === '' || !Number.isInteger(Number(remainingInputs[row.id])) || Number(remainingInputs[row.id]) < 0} onClick={() => change(`/sprints/${selected.id}/tickets/${row.id}/remaining`, 'PUT', { version: row.remainingVersion, remaining_minutes: Number(remainingInputs[row.id]) })}>Update effort</Button></>}</Stack>)}
      <TextField select label="Burndown unit" value={burndownUnit} onChange={event => setBurndownUnit(event.target.value as 'TICKETS' | 'HOURS')} sx={{ maxWidth: 180 }}><MenuItem value="TICKETS">Tickets</MenuItem><MenuItem value="HOURS">Minutes (HOURS series)</MenuItem></TextField>
      {burndownPoints.length === 0 ? <Typography variant="body2">No recorded daily snapshots yet.</Typography> : <Box sx={{ overflowX: 'auto' }}><Table size="small" aria-label="Stored sprint burndown snapshots"><TableHead><TableRow><TableCell>Day</TableCell><TableCell>Ideal remaining</TableCell><TableCell>Actual remaining</TableCell><TableCell>Scope added</TableCell><TableCell>Done</TableCell><TableCell>Source</TableCell></TableRow></TableHead><TableBody>{burndownPoints.map(point => <TableRow key={point.localDate} selected={selectedDay === point.localDate} hover onClick={() => setSelectedDay(point.localDate)} sx={{ cursor: 'pointer' }}><TableCell>{point.localDate}</TableCell><TableCell>{point.idealRemaining == null ? 'Unavailable' : point.idealRemaining.toFixed(1)}</TableCell><TableCell>{point.actualRemaining}</TableCell><TableCell>{point.scopeAdded}</TableCell><TableCell>{point.closedCount}</TableCell><TableCell>{point.freshness} · v{point.version}</TableCell></TableRow>)}</TableBody></Table></Box>}
      {burndownPoints.find(point => point.localDate === selectedDay) && <Typography variant="body2">{selectedDay} source events: {burndownPoints.find(point => point.localDate === selectedDay)?.sourceEventIds.join(', ') || 'none recorded'}</Typography>}
      {teamRetro && <Stack spacing={0.5}><Typography variant="subtitle1">Team retrospective ({teamRetro.submittedEmployeeCount} contributors)</Typography>{teamRetro.responses.length === 0 && <Typography variant="body2">No shared responses submitted.</Typography>}{teamRetro.responses.map(row => <Typography key={row.id} variant="body2">{row.question}: {row.text}</Typography>)}</Stack>}
    </>}
    {provider === 'MANUAL' && canManage && <>
      <Typography variant="subtitle1">Plan a manual sprint</Typography>
      <TextField label="Sprint name" value={name} onChange={event => setName(event.target.value)} />
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
        <TextField label="Start" type="date" value={startDate} onChange={event => setStartDate(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
        <TextField label="End" type="date" value={endDate} onChange={event => setEndDate(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
        <TextField label="Release" type="date" value={releaseDate} onChange={event => setReleaseDate(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
        <Button variant="outlined" disabled={busy || !name.trim() || !startDate || !endDate || !releaseDate} onClick={create}>Create sprint</Button>
      </Stack>
      {selected && selected.state !== 'CLOSED' && <>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
          <TextField select label="Commit ticket" value={ticketId} onChange={event => setTicketId(event.target.value)} sx={{ minWidth: 220 }}><MenuItem value="">Select ticket</MenuItem>{tickets.map(row => <MenuItem key={row.id} value={row.id}>{row.title}</MenuItem>)}</TextField>
          <TextField label="Estimate hours" type="number" value={estimateHours} onChange={event => setEstimateHours(event.target.value)} slotProps={{ htmlInput: { min: 0, step: 0.25 } }} />
          <Button disabled={busy || !ticketId || estimateHours === ''} onClick={() => change(`/sprints/${selected.id}/tickets`, 'POST', { ticket_id: ticketId, estimate_minutes: Math.round(Number(estimateHours) * 60) })}>Add ticket</Button>
        </Stack>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
          <TextField select label="Employee capacity" value={capacityEmployeeId} onChange={event => setCapacityEmployeeId(event.target.value)} sx={{ minWidth: 220 }}><MenuItem value="">Select employee</MenuItem>{employees.map(row => <MenuItem key={row.id} value={row.id}>{row.name}</MenuItem>)}</TextField>
          <TextField label="Bandwidth %" type="number" value={bandwidth} onChange={event => setBandwidth(event.target.value)} slotProps={{ htmlInput: { min: 0, max: 100 } }} />
          <Button disabled={busy || !capacityEmployeeId} onClick={() => change(`/sprints/${selected.id}/capacity`, 'PUT', { employee_id: capacityEmployeeId, bandwidth_pct: Number(bandwidth), version: existingCapacity?.version ?? null })}>Set capacity</Button>
        </Stack>
        {selected.state === 'PLANNED' && <Button variant="outlined" disabled={busy} onClick={() => change(`/sprints/${selected.id}/start`, 'POST')}>Start sprint and capture baseline</Button>}
        {selected.state === 'ACTIVE' && <Button variant="outlined" disabled={busy} onClick={() => change(`/sprints/${selected.id}/snapshots/run-now`, 'POST')}>Capture daily snapshot</Button>}
        {selected.state === 'ACTIVE' && <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}><TextField label="Closure exception reason (if tickets remain)" value={closeReason} onChange={event => setCloseReason(event.target.value)} fullWidth /><Button variant="outlined" disabled={busy} onClick={() => change(`/sprints/${selected.id}/close`, 'POST', { exception_reason: closeReason.trim() || null })}>Close sprint</Button></Stack>}
      </>}
    </>}
  </Stack></CardContent></Card>;
}
