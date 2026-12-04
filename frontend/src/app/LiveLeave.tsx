import { Alert, Box, Button, Card, CardContent, Stack, TextField, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { api } from '../api/client';

type Leave = { id: string; employee_id: string; start_date: string; end_date: string; partial_minutes: number | null; status: string; version: number };

function errorText(error: unknown) { return error instanceof Error ? error.message : 'Request failed'; }

export default function LiveLeave({ employeeId, role }: { employeeId: string; role: string }) {
  const [leaves, setLeaves] = useState<Leave[]>([]);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [partialMinutes, setPartialMinutes] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function reload() { setLeaves(await api<Leave[]>('/leaves')); }
  useEffect(() => { reload().catch(error => setError(errorText(error))); }, []);

  async function create() {
    setBusy(true); setError('');
    try {
      await api('/leaves', { method: 'POST', body: JSON.stringify({ start_date: startDate, end_date: endDate, ...(partialMinutes ? { partial_minutes: Number(partialMinutes) } : {}) }) });
      setStartDate(''); setEndDate(''); setPartialMinutes(''); await reload();
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function cancel(leave: Leave) {
    setBusy(true); setError('');
    try { await api(`/leaves/${leave.id}/cancel`, { method: 'POST', body: JSON.stringify({ version: leave.version }) }); await reload(); }
    catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function decide(leave: Leave, decision: 'APPROVED' | 'REJECTED') {
    setBusy(true); setError('');
    try { await api(`/leaves/${leave.id}/decision`, { method: 'POST', body: JSON.stringify({ version: leave.version, decision }) }); await reload(); }
    catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function decideCancellation(leave: Leave, approve: boolean) {
    setBusy(true); setError('');
    try { await api(`/leaves/${leave.id}/cancellation-decision`, { method: 'POST', body: JSON.stringify({ version: leave.version, approve }) }); await reload(); }
    catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  return <Card><CardContent><Stack spacing={2}>
    <Typography variant="h6">Leave and capacity</Typography>
    {error && <Alert severity="error">{error}</Alert>}
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1}>
      <TextField label="From" type="date" value={startDate} onChange={event => setStartDate(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
      <TextField label="To" type="date" value={endDate} onChange={event => setEndDate(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
      <TextField label="Partial minutes (optional)" type="number" value={partialMinutes} onChange={event => setPartialMinutes(event.target.value)} slotProps={{ htmlInput: { min: 1, max: 480 } }} />
      <Button variant="outlined" disabled={busy || !startDate || !endDate} onClick={create}>Request leave</Button>
    </Stack>
    <Box>{leaves.map(leave => <Stack key={leave.id} direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems="center" sx={{ py: 0.5 }}>
      <Typography variant="body2">{leave.employee_id}: {leave.start_date} to {leave.end_date}{leave.partial_minutes ? ` · ${leave.partial_minutes} min` : ''} · {leave.status}</Typography>
      {leave.employee_id === employeeId && ['PENDING', 'APPROVED'].includes(leave.status) && <Button size="small" disabled={busy} onClick={() => cancel(leave)}>{leave.status === 'PENDING' ? 'Cancel' : 'Request cancellation'}</Button>}
      {leave.employee_id !== employeeId && ['ADMIN', 'MANAGER'].includes(role) && leave.status === 'PENDING' && <><Button size="small" disabled={busy} onClick={() => decide(leave, 'APPROVED')}>Approve</Button><Button size="small" disabled={busy} onClick={() => decide(leave, 'REJECTED')}>Reject</Button></>}
      {leave.employee_id !== employeeId && ['ADMIN', 'MANAGER'].includes(role) && leave.status === 'CANCELLATION_REQUESTED' && <><Button size="small" disabled={busy} onClick={() => decideCancellation(leave, true)}>Approve cancellation</Button><Button size="small" disabled={busy} onClick={() => decideCancellation(leave, false)}>Keep approved</Button></>}
    </Stack>)}</Box>
  </Stack></CardContent></Card>;
}
