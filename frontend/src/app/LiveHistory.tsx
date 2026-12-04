import { Alert, Box, Button, Card, CardContent, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { api } from '../api/client';

type Evidence = {
  id: string; type: string; summary: string; occurred_at: string; verification_state: string;
  project_id: string | null; project_name: string | null; sprint_id: string | null; sprint_name: string | null;
  ticket_id: string | null; ticket_title: string | null; source_url: string | null;
  managers: { id: string; name: string }[]; assigned_by: string[];
};
const filterDefaults = { query: '', project: '', sprint: '', manager: '', kind: '', start: '', end: '' };
const dateLabelProps = { inputLabel: { shrink: true } };
function readable(value: string) { return value.toLowerCase().replaceAll('_', ' '); }

type Sprint = { id: string; name: string; state: string; end_date: string };
type Retro = { retro: { id: string; sprint_id: string; employee_id: string | null; state: string; version: number }; responses: { question_key: string; response_text: string; visibility: string }[]; actions: { id: string; title: string; owner_employee_id: string; status: string }[] };
type RetroAction = { id: string; title: string; owner_employee_id: string; status: string };

function message(error: unknown) { return error instanceof Error ? error.message : 'Request failed'; }

export default function LiveHistory({ employeeId, mode = 'work' }: { employeeId: string; mode?: 'work' | 'retros' }) {
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [filters, setFilters] = useState(filterDefaults);
  const [loading, setLoading] = useState(true);
  const [sprints, setSprints] = useState<Sprint[]>([]);
  const [retros, setRetros] = useState<Retro[]>([]);
  const [actions, setActions] = useState<RetroAction[]>([]);
  const [achievement, setAchievement] = useState('');
  const [privateReflection, setPrivateReflection] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function refresh() {
    if (mode === 'work') {
      setEvidence(await api<Evidence[]>('/evidence'));
      return;
    }
    const [sprintRows, retroRows, actionRows] = await Promise.all([api<Sprint[]>('/sprints'), api<Retro[]>('/retrospectives'), api<RetroAction[]>('/retro-actions')]);
    setSprints(sprintRows); setRetros(retroRows); setActions(actionRows);
  }
  useEffect(() => {
    setLoading(true); setError('');
    refresh().catch(error => setError(message(error))).finally(() => setLoading(false));
  }, [employeeId, mode]);

  async function createRetro(sprintId: string) {
    setBusy(true); setError('');
    try { await api('/retrospectives', { method: 'POST', body: JSON.stringify({ sprint_id: sprintId }) }); await refresh(); }
    catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function saveRetro(retro: Retro, questionKey: string, responseText: string, visibility: string) {
    setBusy(true); setError('');
    try { await api(`/retrospectives/${retro.retro.id}/responses/${questionKey}`, { method: 'PUT', body: JSON.stringify({ version: retro.retro.version, response_text: responseText, visibility }) }); await refresh(); }
    catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function submitRetro(retro: Retro) {
    setBusy(true); setError('');
    try { await api(`/retrospectives/${retro.retro.id}/submit`, { method: 'POST', body: JSON.stringify({ version: retro.retro.version }) }); await refresh(); }
    catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function completeAction(actionId: string) {
    setBusy(true); setError('');
    try { await api(`/retro-actions/${actionId}`, { method: 'PATCH', body: JSON.stringify({ status: 'DONE' }) }); await refresh(); }
    catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  const active = sprints.filter(item => item.state === 'ACTIVE' || item.state === 'ENDED_AWAITING_CLOSURE');
  const projects = new Map(evidence.flatMap(row => row.project_id ? [[row.project_id, row.project_name || row.project_id] as const] : []));
  const sprintOptions = new Map(evidence.flatMap(row => row.sprint_id && (!filters.project || row.project_id === filters.project)
    ? [[row.sprint_id, row.sprint_name || row.sprint_id] as const] : []));
  const managers = new Map(evidence.flatMap(row => row.managers.map(manager => [manager.id, manager.name] as const)));
  const kinds = [...new Set(evidence.map(row => row.type))].sort();
  const query = filters.query.trim().toLowerCase();
  const visibleEvidence = evidence.filter(row => {
    const day = row.occurred_at.slice(0, 10);
    const searchText = [row.summary, row.ticket_title, row.ticket_id, row.project_name, row.sprint_name, ...row.assigned_by, ...row.managers.map(manager => manager.name)].join(' ').toLowerCase();
    return (!filters.project || row.project_id === filters.project)
      && (!filters.sprint || row.sprint_id === filters.sprint)
      && (!filters.manager || row.managers.some(manager => manager.id === filters.manager))
      && (!filters.kind || row.type === filters.kind)
      && (!filters.start || day >= filters.start) && (!filters.end || day <= filters.end)
      && searchText.includes(query);
  });

  return <Card><CardContent><Stack spacing={2}>
    <Typography variant="h6">{mode === 'work' ? 'Evidence timeline' : 'Retrospectives and actions'}</Typography>
    {error && <Alert severity="error">{error}</Alert>}
    {mode === 'work' && <>
      <TextField size="small" label="Search work history" value={filters.query} onChange={event => setFilters({ ...filters, query: event.target.value })} />
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(3, minmax(0, 1fr))' }, gap: 2 }}>
        <TextField select size="small" label="Project" value={filters.project} onChange={event => setFilters({ ...filters, project: event.target.value, sprint: '' })}>
          <MenuItem value="">All projects</MenuItem>
          {[...projects].map(([id, name]) => <MenuItem key={id} value={id}>{name}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Sprint" value={filters.sprint} onChange={event => setFilters({ ...filters, sprint: event.target.value })}>
          <MenuItem value="">All sprints</MenuItem>
          {[...sprintOptions].map(([id, name]) => <MenuItem key={id} value={id}>{name}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Manager at time of work" value={filters.manager} onChange={event => setFilters({ ...filters, manager: event.target.value })}>
          <MenuItem value="">All managers</MenuItem>
          {[...managers].map(([id, name]) => <MenuItem key={id} value={id}>{name}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Work type" value={filters.kind} onChange={event => setFilters({ ...filters, kind: event.target.value })}>
          <MenuItem value="">All work types</MenuItem>
          {kinds.map(kind => <MenuItem key={kind} value={kind}>{readable(kind)}</MenuItem>)}
        </TextField>
        <TextField size="small" label="From" type="date" slotProps={dateLabelProps} value={filters.start} onChange={event => setFilters({ ...filters, start: event.target.value })} />
        <TextField size="small" label="To" type="date" slotProps={dateLabelProps} value={filters.end} onChange={event => setFilters({ ...filters, end: event.target.value })} />
      </Box>
      <Stack direction="row" alignItems="center" justifyContent="space-between">
        <Typography variant="body2" role="status">{loading ? 'Loading work history...' : `${visibleEvidence.length} of ${evidence.length} entries`}</Typography>
        <Button size="small" onClick={() => setFilters(filterDefaults)}>Clear filters</Button>
      </Stack>
      {!loading && !error && visibleEvidence.length === 0 && <Typography>{evidence.length ? 'No work matches these filters.' : 'No work history recorded yet.'}</Typography>}
      {visibleEvidence.map(item => <Box key={item.id} sx={{ borderTop: 1, borderColor: 'divider', pt: 2 }}>
        <Typography variant="body2" color="text.secondary">{item.occurred_at.slice(0, 10)} &middot; {readable(item.type)} &middot; {readable(item.verification_state)}</Typography>
        <Typography variant="subtitle1">{item.summary}</Typography>
        {(item.project_name || item.sprint_name || item.ticket_title) && <Typography variant="body2">{[item.project_name, item.sprint_name, item.ticket_title].filter(Boolean).join(' / ')}</Typography>}
        {item.managers.length > 0 && <Typography variant="body2">Managers at time of work: {item.managers.map(manager => manager.name).join(', ')}</Typography>}
        {item.assigned_by.length > 0 && <Typography variant="body2">Assigned by: {item.assigned_by.join(', ')}</Typography>}
        {item.source_url && /^https?:\/\//i.test(item.source_url) && <Button size="small" href={item.source_url} target="_blank" rel="noopener noreferrer">Open source ticket</Button>}
      </Box>)}
    </>}
    {mode === 'retros' && <>
    {retros.filter(item => item.retro.employee_id === employeeId).length === 0 && active.length === 0 && <Typography color="text.secondary">No retrospectives are available yet.</Typography>}
    {active.filter(sprint => !retros.some(item => item.retro.sprint_id === sprint.id && item.retro.employee_id === employeeId)).map(sprint => <Button key={sprint.id} variant="outlined" disabled={busy} onClick={() => createRetro(sprint.id)}>Start my {sprint.name} retrospective</Button>)}
    {retros.filter(item => item.retro.employee_id === employeeId).map(item => <Box key={item.retro.id} sx={{ borderTop: 1, borderColor: 'divider', pt: 2 }}><Stack spacing={1}>
      <Typography variant="subtitle1">{item.retro.sprint_id} · {item.retro.state}</Typography>
      {item.responses.map(response => <Typography key={response.question_key} variant="body2">{response.question_key}: {response.response_text} ({response.visibility})</Typography>)}
      {item.retro.state === 'DRAFT' && <>
        <TextField label="Achievements" value={achievement} onChange={event => setAchievement(event.target.value)} multiline />
        <Button disabled={busy || !achievement.trim()} onClick={() => saveRetro(item, 'achievements', achievement, 'MANAGER_SHARED')}>Save achievements</Button>
        <TextField label="Private reflection" value={privateReflection} onChange={event => setPrivateReflection(event.target.value)} multiline />
        <Button disabled={busy || !privateReflection.trim()} onClick={() => saveRetro(item, 'private_reflection', privateReflection, 'PRIVATE')}>Save private reflection</Button>
        <Button variant="contained" disabled={busy} onClick={() => submitRetro(item)}>Submit retrospective after sprint end</Button>
      </>}
    </Stack></Box>)}
    <Typography variant="subtitle1">My retrospective actions</Typography>
    {actions.filter(action => action.owner_employee_id === employeeId).length === 0 && <Typography variant="body2" color="text.secondary">No actions assigned.</Typography>}
    {actions.filter(action => action.owner_employee_id === employeeId).map(action => <Stack key={action.id} direction="row" spacing={1}><Typography>{action.title} · {action.status}</Typography>{action.status !== 'DONE' && <Button size="small" disabled={busy} onClick={() => completeAction(action.id)}>Complete</Button>}</Stack>)}
    </>}
  </Stack></CardContent></Card>;
}
