import { Button, Card, Checkbox, Chip, InputAdornment, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import FilterAltRoundedIcon from '@mui/icons-material/FilterAltRounded';
import FileDownloadRoundedIcon from '@mui/icons-material/FileDownloadRounded';
import { PageHeader, StatusChip } from '../components/Shared';
import { workItems } from '../data/mock';

export default function WorkItems() {
  return <><PageHeader title="Work items" description="Search and inspect normalized work from Jira and Azure DevOps." actions={<><Button variant="outlined" startIcon={<FileDownloadRoundedIcon />}>Export</Button><Button variant="contained">Open in Jira</Button></>} />
    <Card><Stack direction={{ xs: 'column', sm: 'row' }} p={2} gap={1.5}><TextField size="small" placeholder="Search key, title or assignee" sx={{ flex: 1 }} slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchRoundedIcon /></InputAdornment> } }} /><Button variant="outlined" startIcon={<FilterAltRoundedIcon />}>Filters</Button><Chip label="Sprint 24" onDelete={() => {}} /></Stack>
      <Table><TableHead><TableRow><TableCell padding="checkbox"><Checkbox /></TableCell><TableCell>Work item</TableCell><TableCell>Status</TableCell><TableCell>Assignee</TableCell><TableCell>Points</TableCell><TableCell>Last update</TableCell></TableRow></TableHead><TableBody>{workItems.map(x => <TableRow hover key={x.key}><TableCell padding="checkbox"><Checkbox /></TableCell><TableCell><Typography color="primary.main" fontWeight={800} variant="caption">{x.key}</Typography><Typography fontWeight={650}>{x.title}</Typography></TableCell><TableCell><StatusChip status={x.status} /></TableCell><TableCell>{x.assignee}</TableCell><TableCell>{x.points}</TableCell><TableCell sx={{ color: 'text.secondary' }}>{x.updated}</TableCell></TableRow>)}</TableBody></Table>
    </Card>
  </>;
}
