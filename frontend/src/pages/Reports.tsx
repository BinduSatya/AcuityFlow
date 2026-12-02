import { Button, Card, Grid, Stack, Typography } from '@mui/material';
import AddRoundedIcon from '@mui/icons-material/AddRounded';
import DownloadRoundedIcon from '@mui/icons-material/DownloadRounded';
import ScheduleRoundedIcon from '@mui/icons-material/ScheduleRounded';
import { PageHeader, StatusChip } from '../components/Shared';

const reports = [
  { title: 'Daily engineering brief', schedule: 'Weekdays · 5:30 PM', recipients: 'Engineering leads', status: 'Active', last: 'Today, 5:31 PM' },
  { title: 'Sprint risk digest', schedule: 'Mon, Wed, Fri · 10:00 AM', recipients: 'Delivery managers', status: 'Active', last: 'Today, 10:02 AM' },
  { title: 'End-of-sprint summary', schedule: 'Sprint close', recipients: 'Leadership', status: 'Draft', last: 'Never' },
];
export default function Reports() { return <><PageHeader title="Reports & summaries" description="Generate source-linked updates from frozen sprint snapshots." actions={<Button variant="contained" startIcon={<AddRoundedIcon />}>New report</Button>} /><Grid container spacing={2}>{reports.map(r => <Grid key={r.title} size={{ xs: 12, md: 6, xl: 4 }}><Card sx={{ p: 2.3 }}><Stack direction="row" justifyContent="space-between"><ScheduleRoundedIcon color="primary" /><StatusChip status={r.status} /></Stack><Typography variant="h6" mt={2}>{r.title}</Typography><Typography color="text.secondary" variant="body2" mt={.7}>{r.schedule}</Typography><Typography variant="body2" mt={2}>Recipients: <b>{r.recipients}</b></Typography><Typography variant="caption" color="text.secondary">Last generated: {r.last}</Typography><Stack direction="row" gap={1} mt={2.2}><Button variant="outlined" fullWidth>Edit</Button><Button variant="contained" fullWidth startIcon={<DownloadRoundedIcon />}>Generate</Button></Stack></Card></Grid>)}</Grid></>; }
