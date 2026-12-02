import { Box, Button, Card, Grid, LinearProgress, Stack, Typography } from '@mui/material';
import PersonAddAltRoundedIcon from '@mui/icons-material/PersonAddAltRounded';
import { PageHeader, Person, StatusChip } from '../components/Shared';
import { team } from '../data/mock';

export default function People() {
  return <><PageHeader title="People & capacity" description="Understand workload, delivery patterns and where support is needed—without turning signals into ratings." actions={<Button variant="contained" startIcon={<PersonAddAltRoundedIcon />}>Manage team</Button>} />
    <Grid container spacing={2}>{team.map(p => <Grid key={p.name} size={{ xs: 12, sm: 6, xl: 3 }}><Card sx={{ p: 2.3 }}><Person initials={p.initials} name={p.name} sub={p.role} /><Stack direction="row" justifyContent="space-between" mt={2.5}><Typography variant="body2" color="text.secondary">Assigned capacity</Typography><Typography fontWeight={750}>{p.load}%</Typography></Stack><LinearProgress variant="determinate" value={p.load} color={p.load > 85 ? 'warning' : 'primary'} sx={{ my: 1, height: 7, borderRadius: 8 }} /><Stack direction="row" justifyContent="space-between" mt={2}><Box><Typography variant="h6">{p.done}</Typography><Typography variant="caption" color="text.secondary">Items delivered</Typography></Box><Box textAlign="right"><StatusChip status={p.risk === 'Healthy' ? 'Healthy' : p.risk.includes('blocker') ? 'Blocked' : 'Medium'} /><Typography variant="caption" display="block" mt={.5} color="text.secondary">{p.risk}</Typography></Box></Stack><Button fullWidth sx={{ mt: 2 }}>View evidence</Button></Card></Grid>)}</Grid>
  </>;
}
