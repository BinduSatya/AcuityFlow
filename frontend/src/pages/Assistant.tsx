import { useState } from 'react';
import { Avatar, Box, Button, Card, Chip, IconButton, InputAdornment, Stack, TextField, Typography } from '@mui/material';
import AutoAwesomeRoundedIcon from '@mui/icons-material/AutoAwesomeRounded';
import SendRoundedIcon from '@mui/icons-material/SendRounded';
import ThumbUpAltOutlinedIcon from '@mui/icons-material/ThumbUpAltOutlined';
import ThumbDownAltOutlinedIcon from '@mui/icons-material/ThumbDownAltOutlined';
import { PageHeader, SourceLink } from '../components/Shared';

export default function Assistant() {
  const [query, setQuery] = useState('');
  const suggestions = ['What can delay Sprint 24?', 'Who needs support today?', 'Summarize changes since yesterday'];
  return <><PageHeader eyebrow="PERMISSION-AWARE AI" title="Ask Acuity" description="Ask operational questions and inspect the exact evidence behind every answer." />
    <Card sx={{ maxWidth: 940, mx: 'auto', overflow: 'hidden' }}><Box sx={{ p: { xs: 2, md: 3 }, minHeight: 430, bgcolor: '#FBFCFE' }}>
      <Stack direction="row" gap={1.4} alignItems="flex-start"><Avatar sx={{ bgcolor: '#5B5BD6' }}><AutoAwesomeRoundedIcon fontSize="small" /></Avatar><Box><Card sx={{ p: 2, maxWidth: 700, bgcolor: 'white' }}><Typography fontWeight={700}>Sprint 24 is currently on track, but two issues could affect the goal:</Typography><Typography mt={1.5}>1. <b>AF-128</b> has been blocked for 2 days because the SSO callback still fails intermittently.</Typography><Typography mt={1}>2. <b>AF-104</b> is waiting on a finance API decision and has no recent update.</Typography><Typography mt={1.5}>If both remain blocked tomorrow, delivery confidence is projected to fall from 82% to 73%.</Typography><Stack direction="row" gap={2} mt={1.5}><SourceLink label="AF-128 · updated 31h ago" /><SourceLink label="AF-104 · updated 3d ago" /></Stack></Card><Stack direction="row" alignItems="center" gap={.5} mt={.7}><Typography variant="caption" color="text.secondary">Generated from 6 authorized records</Typography><IconButton size="small"><ThumbUpAltOutlinedIcon fontSize="inherit" /></IconButton><IconButton size="small"><ThumbDownAltOutlinedIcon fontSize="inherit" /></IconButton></Stack></Box></Stack>
    </Box><Box sx={{ p: 2, borderTop: '1px solid #E8EBF1' }}><Stack direction="row" gap={1} mb={1.5} sx={{ overflowX: 'auto' }}>{suggestions.map(s => <Chip key={s} label={s} onClick={() => setQuery(s)} variant="outlined" />)}</Stack><TextField fullWidth value={query} onChange={e => setQuery(e.target.value)} placeholder="Ask about this sprint, a risk, person or delivery trend…" multiline maxRows={4} slotProps={{ input: { endAdornment: <InputAdornment position="end"><Button variant="contained" endIcon={<SendRoundedIcon />}>Ask</Button></InputAdornment> } }} /><Typography variant="caption" color="text.secondary" display="block" mt={1}>Answers respect project and review permissions. AI-generated insights should be verified before decisions.</Typography></Box></Card>
  </>;
}
