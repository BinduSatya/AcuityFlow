import { Alert, Button, Card, CardContent, Stack, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { api } from '../api/client';

type Notification = { id: string; content_ref: string; state: string; created_at: string };
type Checkin = { id: string; project_id: string; local_date: string; state: string };
type Report = {
  id: string;
  project_id: string;
  local_date: string;
  version: number;
  facts: { checkinState: string; openTicketIds: string[]; blockedTicketIds: string[]; completedTodayIds: string[] };
};

export default function LiveInbox({ revision, projects }: { revision: number; projects: { id: string; name: string }[] }) {
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [checkins, setCheckins] = useState<Checkin[]>([]);
  const [reports, setReports] = useState<Report[]>([]);
  const [previewId, setPreviewId] = useState('');
  const [readingId, setReadingId] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    setLoading(true);
    setError('');
    Promise.all([
      api<Notification[]>('/notifications', options),
      api<Checkin[]>('/checkins', options),
      api<Report[]>('/reports', options),
    ]).then(([inbox, drafts, summaries]) => {
      if (controller.signal.aborted) return;
      setNotifications(inbox.sort((left, right) => right.created_at.localeCompare(left.created_at)));
      setCheckins(drafts);
      setReports(summaries);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setError(error instanceof Error ? error.message : 'Could not load notifications');
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [revision, refresh]);

  async function markRead(id: string) {
    setReadingId(id);
    setError('');
    try {
      const updated = await api<Notification>(`/notifications/${encodeURIComponent(id)}/read`, { method: 'POST' });
      setNotifications(rows => rows.map(row => row.id === id ? updated : row));
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Could not mark notification as read');
    } finally {
      setReadingId('');
    }
  }

  return <Card><CardContent><Stack spacing={2}>
    <Stack direction="row" spacing={2} alignItems="center">
      <Typography variant="h6">Inbox</Typography>
      <Button size="small" disabled={loading || Boolean(readingId)} onClick={() => setRefresh(value => value + 1)}>Refresh inbox</Button>
    </Stack>
    {error && <Alert severity="error">{error}</Alert>}
    {loading && <Typography role="status">Loading notifications...</Typography>}
    {!loading && !error && notifications.length === 0 && <Typography>No notifications yet.</Typography>}
    {notifications.map(notification => {
      const checkin = checkins.find(row => row.id === notification.content_ref);
      const report = reports.find(row => row.id === notification.content_ref);
      const item = report ?? checkin;
      const project = projects.find(row => row.id === item?.project_id);
      const subject = report ? 'Daily report' : checkin ? 'Daily check-in' : 'Workflow notification';
      return <Stack key={notification.id} spacing={1} sx={{ borderTop: 1, borderColor: 'divider', pt: 1 }}>
        <Typography variant="subtitle1">{subject}{project ? ` · ${project.name}` : ''}{item ? ` · ${item.local_date}` : ''}</Typography>
        <Typography variant="body2">{notification.state === 'UNREAD' ? 'Unread' : 'Read'}{checkin ? ` · ${checkin.state === 'SUBMITTED' ? 'Submitted' : 'Awaiting submission'}` : ''}{report ? ` · Version ${report.version}` : ''}</Typography>
        <Stack direction="row" spacing={1}>
          {notification.state === 'UNREAD' && <Button size="small" disabled={loading || Boolean(readingId)} onClick={() => markRead(notification.id)}>Mark as read</Button>}
          {item && <Button size="small" aria-expanded={previewId === notification.id} onClick={() => setPreviewId(id => id === notification.id ? '' : notification.id)}>{previewId === notification.id ? 'Hide email preview' : 'Preview email'}</Button>}
        </Stack>
        {previewId === notification.id && item && <Alert severity="info">
          <Typography variant="subtitle2">Local email preview</Typography>
          <Typography variant="body2">{subject} &middot; {item.local_date}</Typography>
          {report ? <>
            <Typography variant="body2">Check-in status: {report.facts.checkinState}</Typography>
            <Typography variant="body2">{report.facts.openTicketIds.length} open · {report.facts.blockedTicketIds.length} blocked · {report.facts.completedTodayIds.length} completed</Typography>
          </> : <Typography variant="body2">Open AcuityFlow to review your daily check-in.</Typography>}
        </Alert>}
      </Stack>;
    })}
  </Stack></CardContent></Card>;
}
