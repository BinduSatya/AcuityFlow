import { Alert, Box, Button, Card, CardContent, Stack, TextField, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { api } from '../api/client';

type Evidence = { id: string; type: string; summary: string; occurred_at: string; verification_state: string };
type Sprint = { id: string; name: string; state: string; end_date: string };
type Retro = { retro: { id: string; sprint_id: string; employee_id: string | null; state: string; version: number }; responses: { question_key: string; response_text: string; visibility: string }[]; actions: { id: string; title: string; owner_employee_id: string; status: string }[] };
type RetroAction = { id: string; title: string; owner_employee_id: string; status: string };

function message(error: unknown) { return error instanceof Error ? error.message : 'Request failed'; }

export default function LiveHistory({ employeeId, mode = 'work' }: { employeeId: string; mode?: 'work' | 'retros' }) {
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [sprints, setSprints] = useState<Sprint[]>([]);
  const [retros, setRetros] = useState<Retro[]>([]);
  const [actions, setActions] = useState<RetroAction[]>([]);
  const [achievement, setAchievement] = useState('');
  const [privateReflection, setPrivateReflection] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function refresh() {
    const [work, sprintRows, retroRows, actionRows] = await Promise.all([api<Evidence[]>('/evidence'), api<Sprint[]>('/sprints'), api<Retro[]>('/retrospectives'), api<RetroAction[]>('/retro-actions')]);
    setEvidence(work); setSprints(sprintRows); setRetros(retroRows); setActions(actionRows);
  }
  useEffect(() => { refresh().catch(error => setError(message(error))); }, [employeeId]);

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
  return <Card><CardContent><Stack spacing={2}>
    <Typography variant="h6">{mode === 'work' ? 'Evidence timeline' : 'Retrospectives and actions'}</Typography>
    {error && <Alert severity="error">{error}</Alert>}
    {mode === 'work' && <>
    {evidence.slice(0, 20).map(item => <Typography key={item.id} variant="body2">{item.occurred_at.slice(0, 10)} · {item.type} · {item.summary} ({item.verification_state})</Typography>)}
    {evidence.length === 0 && <Typography variant="body2">No accessible evidence.</Typography>}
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
