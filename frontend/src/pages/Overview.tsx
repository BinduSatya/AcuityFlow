import { Box, Button, Card, Grid, LinearProgress, Stack, Typography } from '@mui/material';
import SyncRoundedIcon from '@mui/icons-material/SyncRounded';
import AddRoundedIcon from '@mui/icons-material/AddRounded';
import { metrics, risks, team } from '../data/mock';
import { MetricCard, PageHeader, Person, StatusChip } from '../components/Shared';

export default function Overview() {
  return <>
    <PageHeader eyebrow="SPRINT 24 · DAY 7 OF 10" title="Good afternoon, Amarnadh" description="Here’s what needs your attention before today’s stand-up." actions={<><Button variant="outlined" startIcon={<SyncRoundedIcon />}>Sync now</Button><Button variant="contained" startIcon={<AddRoundedIcon />}>Create report</Button></>} />
    <Grid container spacing={2}>{metrics.map(m => <Grid key={m.label} size={{ xs: 12, sm: 6, xl: 3 }}><MetricCard {...m} /></Grid>)}</Grid>
    <Grid container spacing={2} mt={.5}>
      <Grid size={{ xs: 12, lg: 8 }}><Card sx={{ p: 2.5 }}>
        <Stack direction="row" justifyContent="space-between" alignItems="center"><Box><Typography variant="h6">Delivery trajectory</Typography><Typography variant="body2" color="text.secondary">Points completed vs ideal burn-up</Typography></Box><StatusChip status="On track" /></Stack>
        <Box className="chart-grid" sx={{ height: 230, mt: 3, position: 'relative', borderBottom: '1px solid #dfe4ec' }}>
          <svg viewBox="0 0 700 220" width="100%" height="100%" preserveAspectRatio="none" aria-label="Delivery trajectory chart"><path d="M0 205 C100 190,130 175,190 165 S300 135,350 120 S450 92,520 76 S610 52,700 36" fill="none" stroke="#C9CED8" strokeWidth="3" strokeDasharray="8 8"/><path d="M0 208 C80 205,120 184,185 177 S280 150,350 146 S430 102,500 96 S620 72,700 66" fill="none" stroke="#5B5BD6" strokeWidth="5" strokeLinecap="round"/><circle cx="700" cy="66" r="7" fill="#5B5BD6" stroke="white" strokeWidth="4"/></svg>
        </Box>
        <Stack direction="row" justifyContent="space-between" mt={1} color="text.secondary">{['Day 1','Day 3','Day 5','Day 7','Day 10'].map(x => <Typography variant="caption" key={x}>{x}</Typography>)}</Stack>
      </Card></Grid>
      <Grid size={{ xs: 12, lg: 4 }}><Card sx={{ p: 2.5, height: '100%' }}><Typography variant="h6">Team pulse</Typography><Typography variant="body2" color="text.secondary" mb={1.5}>Capacity and delivery health</Typography>{team.slice(0,3).map(p => <Stack key={p.name} direction="row" alignItems="center" justifyContent="space-between" py={1.3}><Person initials={p.initials} name={p.name} sub={`${p.done} items delivered`} /><Box width={84}><Stack direction="row" justifyContent="space-between"><Typography variant="caption">Load</Typography><Typography variant="caption" fontWeight={700}>{p.load}%</Typography></Stack><LinearProgress variant="determinate" value={p.load} color={p.load > 85 ? 'warning' : 'primary'} sx={{ mt: .5, height: 5, borderRadius: 5 }} /></Box></Stack>)}</Card></Grid>
      <Grid size={12}><Card sx={{ overflow: 'hidden' }}><Stack direction="row" justifyContent="space-between" alignItems="center" p={2.5}><Box><Typography variant="h6">Risks requiring attention</Typography><Typography variant="body2" color="text.secondary">AI signals backed by source evidence</Typography></Box><Button>View all risks</Button></Stack>{risks.map((r, i) => <Stack key={r.id} direction={{ xs: 'column', md: 'row' }} gap={1.5} alignItems={{ md: 'center' }} p={2.2} sx={{ borderTop: i === 0 ? '1px solid #E8EBF1' : '1px solid #EEF1F5' }}><Typography fontWeight={800} color="primary.main" width={70}>{r.id}</Typography><Box flex={1}><Typography fontWeight={700}>{r.title}</Typography><Typography variant="body2" color="text.secondary">{r.evidence}</Typography></Box><Typography variant="body2" width={120}>{r.owner}</Typography><StatusChip status={r.severity} /><Button size="small">Review</Button></Stack>)}</Card></Grid>
    </Grid>
  </>;
}
