import { Box, Button, Card, Grid, Stack, Switch, Typography } from '@mui/material';
import ChevronRightRoundedIcon from '@mui/icons-material/ChevronRightRounded';
import { PageHeader } from '../components/Shared';

const sections = [
  { title: 'Organisation & access', body: 'Members, roles, project scopes and SSO settings', items: ['Members and teams', 'Roles and permissions', 'Authentication'] },
  { title: 'Sprint intelligence', body: 'Signals, schedules and confidence thresholds', items: ['Risk rules', 'Working calendars', 'Notification policies'] },
  { title: 'Review governance', body: 'Templates, rating scales, reviewers and lock rules', items: ['Review templates', 'Rating scales', 'Workflow policies'] },
  { title: 'Platform operations', body: 'Audit, usage, model routing and data retention', items: ['Audit trail', 'AI usage and cost', 'Retention and exports'] },
];
export default function Admin() { return <><PageHeader title="Administration" description="Configure tenant-wide policies without deploying code." /><Grid container spacing={2}>{sections.map(s => <Grid key={s.title} size={{ xs: 12, md: 6 }}><Card sx={{ p: 2.4 }}><Typography variant="h6">{s.title}</Typography><Typography color="text.secondary" variant="body2" mb={2}>{s.body}</Typography>{s.items.map(i => <Button key={i} fullWidth color="inherit" endIcon={<ChevronRightRoundedIcon />} sx={{ justifyContent: 'space-between', borderTop: '1px solid #EEF1F5', borderRadius: 0, py: 1.4 }}>{i}</Button>)}</Card></Grid>)}</Grid><Card sx={{ p: 2.5, mt: 2 }}><Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" gap={2}><Box><Typography fontWeight={750}>AI decision-support disclaimer</Typography><Typography color="text.secondary" variant="body2">Show confidence and source evidence beside every AI-generated risk or performance insight.</Typography></Box><Switch defaultChecked /></Stack></Card></>; }
