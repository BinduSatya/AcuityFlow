import { Avatar, Box, Button, Card, Grid, Stack, Typography } from '@mui/material';
import AddRoundedIcon from '@mui/icons-material/AddRounded';
import { PageHeader, StatusChip } from '../components/Shared';

const integrations = [
  { name: 'Jira Cloud', icon: 'J', color: '#166FE5', desc: 'Projects, sprints, work items and webhooks', status: 'Active', meta: 'Last sync 4 minutes ago' },
  { name: 'Microsoft Teams', icon: 'T', color: '#5B5FC7', desc: 'Reminders, daily briefs and escalation', status: 'Active', meta: 'Delivery healthy' },
  { name: 'Azure DevOps', icon: 'A', color: '#0078D4', desc: 'Boards, iterations and work item history', status: 'Available', meta: 'Not connected' },
  { name: 'Email', icon: '@', color: '#D64545', desc: 'Report delivery and fallback notifications', status: 'Active', meta: 'Amazon SES' },
  { name: 'HRIS', icon: 'H', color: '#159B72', desc: 'Employees, teams and reviewer relationships', status: 'Available', meta: 'Not connected' },
  { name: 'Slack', icon: 'S', color: '#5B2D66', desc: 'Reminders and interactive summaries', status: 'Available', meta: 'Not connected' },
];
export default function Integrations() { return <><PageHeader title="Integrations" description="Connect delivery, messaging and people systems through secure, observable adapters." actions={<Button variant="contained" startIcon={<AddRoundedIcon />}>Add integration</Button>} /><Grid container spacing={2}>{integrations.map(x => <Grid key={x.name} size={{ xs: 12, sm: 6, xl: 4 }}><Card sx={{ p: 2.3 }}><Stack direction="row" gap={1.5} alignItems="center"><Avatar variant="rounded" sx={{ bgcolor: x.color, fontWeight: 800 }}>{x.icon}</Avatar><Box flex={1}><Typography fontWeight={750}>{x.name}</Typography><Typography variant="caption" color="text.secondary">{x.meta}</Typography></Box><StatusChip status={x.status} /></Stack><Typography variant="body2" color="text.secondary" mt={2}>{x.desc}</Typography><Button variant="outlined" fullWidth sx={{ mt: 2 }}>{x.status === 'Active' ? 'Manage connection' : 'Connect'}</Button></Card></Grid>)}</Grid></>; }
