import { Alert, Box, Button, Card, CardContent, Stack, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { api } from '../api/client';

type Notification = { id: string; state: string; content_ref: string; created_at: string; logical_key: string };

export default function LiveNotifications({ onOpenReference }: { onOpenReference: (reference: string) => void }) {
  const [rows, setRows] = useState<Notification[]>([]);
  const [error, setError] = useState('');
  const [busyId, setBusyId] = useState('');
  useEffect(() => {
    api<Notification[]>('/notifications').then(setRows).catch(error => setError(error instanceof Error ? error.message : 'Could not load notifications'));
  }, []);
  async function markRead(id: string) {
    setBusyId(id); setError('');
    try {
      const updated = await api<Notification>(`/notifications/${id}/read`, { method: 'POST' });
      setRows(current => current.map(row => row.id === id ? updated : row));
    } catch (error) { setError(error instanceof Error ? error.message : 'Could not mark notification read'); }
    finally { setBusyId(''); }
  }
  return <Card><CardContent><Stack spacing={2}>
    <Box><Typography variant="h6">Inbox</Typography><Typography variant="body2" color="text.secondary">{rows.filter(row => row.state === 'UNREAD').length} unread</Typography></Box>
    {error && <Alert severity="error">{error}</Alert>}
    {rows.length === 0 && <Typography color="text.secondary">No notifications yet.</Typography>}
    {[...rows].reverse().map(row => <Box className="data-row" key={row.id}>
      <Box><Typography variant="body2" sx={{ fontWeight: row.state === 'UNREAD' ? 700 : 500 }}>{row.logical_key.split(':').slice(2).join(' / ').replaceAll('_', ' ') || 'Workspace update'}</Typography><Typography variant="caption" color="text.secondary">{new Date(row.created_at).toLocaleString()} · {row.state.toLowerCase()}</Typography></Box>
      <Stack direction="row" spacing={1}>{row.content_ref && <Button size="small" onClick={() => onOpenReference(row.content_ref)}>Open</Button>}{row.state === 'UNREAD' && <Button size="small" variant="outlined" disabled={busyId === row.id} onClick={() => markRead(row.id)}>Mark read</Button>}</Stack>
    </Box>)}
  </Stack></CardContent></Card>;
}
