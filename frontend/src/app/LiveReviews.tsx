import { Alert, Autocomplete, Box, Button, Card, CardContent, LinearProgress, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { env } from '../config/env';

type Assignment = { id: string; cycle_id: string; employee_id: string; reviewer_id: string; state: string };
type Metric = { id: string; metric_key: string; title: string; rubric: string; field_type: 'RATING' | 'TEXT'; required: boolean; max_score: number | null; weight: number; locked: boolean; sort_order: number };
type ResponseRow = { metric_id: string; response_text: string; human_score: number | null; rationale: string; evidence_ids?: string[] };
type ReviewForm = { id: string; form_type: string; state: string; author_id: string; version: number; responses: ResponseRow[]; attachments: { id: string; media_type: string; scan_status: string }[] };
type ReviewDetail = { assignment: Assignment; cycle: { id: string; name: string; state: string; period_start: string; period_end: string }; metrics: Metric[]; forms: ReviewForm[] };
type Evidence = { id: string; summary: string; occurred_at: string };
type Result = { id: string; final_score: number; consolidated_manager_score: number; published_at: string | null };
type PublishedResult = { id: string; cycle_id: string; employee_id: string; final_score: number; result_version: number; published_at: string | null; correction_reason?: string };
type Template = { id: string; name: string; target_role: string };
type DirectoryEmployee = { id: string; name: string; status: string; role?: string | null };
type Cycle = { id: string; name: string; state: string; period_start: string; period_end: string; common_scale: number };
type FieldEdit = { text: string; score: string; rationale: string; evidenceIds?: string[] };
const emptyField: FieldEdit = { text: '', score: '', rationale: '' };

function openEvidence(id: string) {
  const element = document.getElementById(`review-evidence-${id}`);
  element?.scrollIntoView({ block: 'center' });
  element?.focus({ preventScroll: true });
}

function ReviewComparison({ detail }: { detail: ReviewDetail }) {
  const self = detail.forms.find(form => form.form_type === 'SELF' && form.state === 'SUBMITTED');
  const manager = detail.forms.find(form => form.form_type === 'MANAGER' && form.state === 'SUBMITTED');
  if (!self || !manager) return null;
  return <Stack spacing={2}>
    <Typography variant="subtitle1">Submitted review comparison</Typography>
    {detail.metrics.map(metric => <Stack key={metric.id} spacing={1}>
      <Typography variant="subtitle2">{metric.title}</Typography>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' }, gap: 2 }}>
        {[self, manager].map(form => {
          const response = form.responses.find(row => row.metric_id === metric.id);
          return <Box key={form.id} sx={{ border: 1, borderColor: 'divider', p: 1.5, overflowWrap: 'anywhere' }}>
            <Typography variant="subtitle2">{form.form_type === 'SELF' ? 'Employee' : 'Manager'}</Typography>
            {response?.human_score != null && <Typography variant="body2">{response.human_score} / {metric.max_score}</Typography>}
            <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{response?.response_text || 'No response'}</Typography>
            {response?.rationale && <Typography variant="body2" color="text.secondary">{response.rationale}</Typography>}
          </Box>;
        })}
      </Box>
    </Stack>)}
  </Stack>;
}
type ReviewerException = { id: string; employee_id: string; state: string; reason: string };
type ScopeProject = { id: string; name: string };

function errorText(error: unknown) { return error instanceof Error ? error.message : 'Request failed'; }

export default function LiveReviews({ employeeId, role, employees }: { employeeId: string; role: string; employees: DirectoryEmployee[] }) {
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [detail, setDetail] = useState<ReviewDetail | null>(null);
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [edits, setEdits] = useState<Record<string, FieldEdit>>({});
  const [finalScore, setFinalScore] = useState('');
  const [approvalReason, setApprovalReason] = useState('');
  const [replacementReviewerId, setReplacementReviewerId] = useState('');
  const [reassignmentReason, setReassignmentReason] = useState('');
  const [result, setResult] = useState<Result | null>(null);
  const [published, setPublished] = useState<PublishedResult[]>([]);
  const [correctionTargetId, setCorrectionTargetId] = useState('');
  const [correctionScore, setCorrectionScore] = useState('');
  const [correctionReason, setCorrectionReason] = useState('');
  const [history, setHistory] = useState<PublishedResult[]>([]);
  const [returnFormId, setReturnFormId] = useState('');
  const [returnReason, setReturnReason] = useState('');
  const [draft, setDraft] = useState<{ title: string; text: string; citationIds: string[] } | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [cycles, setCycles] = useState<Cycle[]>([]);
  const [exceptionCycleId, setExceptionCycleId] = useState('');
  const [exceptions, setExceptions] = useState<ReviewerException[]>([]);
  const [scopeProjects, setScopeProjects] = useState<ScopeProject[]>([]);
  const [selectedExceptionId, setSelectedExceptionId] = useState('');
  const [exceptionReviewerId, setExceptionReviewerId] = useState('');
  const [exceptionProjectId, setExceptionProjectId] = useState('');
  const [exceptionReason, setExceptionReason] = useState('');
  const [exportCycleId, setExportCycleId] = useState('');
  const [cycleName, setCycleName] = useState('');
  const [targetEmployeeId, setTargetEmployeeId] = useState('');
  const [templateId, setTemplateId] = useState('');
  const [templateName, setTemplateName] = useState('');
  const [templateMetrics, setTemplateMetrics] = useState<Metric[]>([]);
  const [cycleDates, setCycleDates] = useState({ period_start: '', period_end: '', submission_start: '', submission_deadline: '', reviewer_deadline: '', approval_deadline: '' });

  async function reloadList() {
    const [rows, results, cycleRows] = await Promise.all([api<Assignment[]>('/reviews'), api<PublishedResult[]>('/reviews/results'), api<Cycle[]>('/review-cycles')]);
    setAssignments(rows);
    setPublished(results);
    setCycles(cycleRows);
    setSelectedId(current => current || rows[0]?.id || '');
  }

  async function reloadDetail(id: string) {
    const [review, sources] = await Promise.all([
      api<ReviewDetail>(`/reviews/${id}`),
      api<Evidence[]>(`/reviews/${id}/evidence`),
    ]);
    setDetail(review); setEvidence(sources);
    const initial: Record<string, FieldEdit> = {};
    for (const form of review.forms) for (const response of form.responses) initial[`${form.id}:${response.metric_id}`] = { text: response.response_text, score: response.human_score == null ? '' : String(response.human_score), rationale: response.rationale };
    setEdits(initial);
  }

  useEffect(() => {
    reloadList().catch(error => setError(errorText(error)));
    if (role === 'ADMIN' || role === 'MANAGER') api<Template[]>('/review-templates').then(rows => { setTemplates(rows); setTemplateId(rows[0]?.id || ''); }).catch(error => setError(errorText(error)));
    if (role === 'ADMIN') api<ScopeProject[]>('/projects').then(setScopeProjects).catch(error => setError(errorText(error)));
  }, []);
  useEffect(() => { if (selectedId) reloadDetail(selectedId).catch(error => setError(errorText(error))); }, [selectedId]);
  useEffect(() => {
    if (!templateId) return;
    api<{ template: Template; metrics: Metric[] }>(`/review-templates/${templateId}`)
      .then(item => { setTemplateMetrics(item.metrics); setTemplateName(`${item.template.name} custom`); })
      .catch(error => setError(errorText(error)));
  }, [templateId]);

  function edit(key: string, field: 'text' | 'score' | 'rationale', value: string) {
    setEdits(current => ({ ...current, [key]: { ...(current[key] || emptyField), [field]: value } }));
  }

  async function save(form: ReviewForm, metric: Metric) {
    const value = edits[`${form.id}:${metric.id}`] || emptyField;
    setBusy(true); setError('');
    try {
      await api(`/review-forms/${form.id}/responses/${metric.id}`, { method: 'PUT', body: JSON.stringify({ version: form.version, response_text: value.text, human_score: value.score === '' ? null : Number(value.score), rationale: value.rationale, evidence_ids: value.evidenceIds }) });
      await reloadDetail(selectedId);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function submit(form: ReviewForm) {
    setBusy(true); setError('');
    try {
      await api(`/review-forms/${form.id}/submit`, { method: 'POST', body: JSON.stringify({ version: form.version }) });
      await reloadDetail(selectedId); await reloadList();
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function suggest(metric: Metric) {
    setBusy(true); setError(''); setDraft(null);
    try {
      const value = await api<{ draftText: string; citations: { id: string }[] }>(`/reviews/${selectedId}/field-draft?metric_id=${encodeURIComponent(metric.id)}`, { method: 'POST' });
      setDraft({ title: metric.title, text: value.draftText, citationIds: value.citations.map(item => item.id) });
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function approve() {
    if (!detail) return;
    setBusy(true); setError('');
    try {
      const approved = await api<Result>(`/review-cycles/${detail.cycle.id}/results/${detail.assignment.employee_id}/approve`, { method: 'POST', body: JSON.stringify({ final_score: Number(finalScore), rationale: approvalReason }) });
      setResult(approved);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function reassign() {
    if (!detail) return;
    setBusy(true); setError('');
    try {
      const result = await api<{ assignment: Assignment }>(`/reviews/${detail.assignment.id}/reassign`, { method: 'POST', body: JSON.stringify({ reviewer_id: replacementReviewerId, reason: reassignmentReason.trim() }) });
      setReplacementReviewerId(''); setReassignmentReason('');
      await reloadList(); setSelectedId(result.assignment.id); await reloadDetail(result.assignment.id);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function loadExceptions(cycleId: string) {
    setExceptionCycleId(cycleId); setSelectedExceptionId('');
    if (!cycleId) { setExceptions([]); return; }
    try { setExceptions(await api<ReviewerException[]>(`/review-cycles/${cycleId}/exceptions`)); setError(''); }
    catch (error) { setError(errorText(error)); }
  }

  async function resolveException() {
    if (!exceptionCycleId || !selectedExceptionId) return;
    setBusy(true); setError('');
    try {
      const resolved = await api<{ assignment: Assignment }>(`/review-cycles/${exceptionCycleId}/exceptions/${selectedExceptionId}/resolve`, { method: 'POST', body: JSON.stringify({ reviewer_id: exceptionReviewerId, project_ids: [exceptionProjectId], reason: exceptionReason.trim() }) });
      setSelectedExceptionId(''); setExceptionReviewerId(''); setExceptionProjectId(''); setExceptionReason('');
      await loadExceptions(exceptionCycleId); await reloadList(); setSelectedId(resolved.assignment.id);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function publish() {
    if (!result) return;
    setBusy(true); setError('');
    try {
      setResult(await api<Result>(`/reviews/results/${result.id}/publish`, { method: 'POST' }));
      await reloadDetail(selectedId); await reloadList();
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function downloadReview(resultId: string, fileFormat: 'pdf' | 'docx' | 'xlsx', resourceType: 'review_result' | 'review_cycle' = 'review_result') {
    setBusy(true); setError('');
    try {
      const path = resourceType === 'review_cycle' ? `/review-cycles/${resultId}/exports` : '/exports';
      const body = resourceType === 'review_cycle' ? { format: fileFormat } : { result_id: resultId, format: fileFormat };
      const job = await api<{ id: string }>(path, { method: 'POST', body: JSON.stringify(body) });
      const response = await fetch(`${env.apiBaseUrl}/exports/${job.id}/download`, { credentials: 'include' });
      if (!response.ok) throw new Error(`Export download failed (${response.status})`);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url; link.download = `acuityflow-${resourceType === 'review_cycle' ? 'cycle' : 'review'}.${fileFormat}`; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function showHistory(resultId: string) {
    setBusy(true); setError('');
    try { setHistory(await api<PublishedResult[]>(`/reviews/results/${resultId}/history`)); }
    catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function correctReview() {
    const target = published.find(item => item.id === correctionTargetId);
    if (!target) return;
    setBusy(true); setError('');
    try {
      const corrected = await api<PublishedResult>(`/reviews/results/${target.id}/correct`, { method: 'POST', body: JSON.stringify({ expected_version: target.result_version, final_score: Number(correctionScore), reason: correctionReason.trim() }) });
      setCorrectionTargetId(''); setCorrectionScore(''); setCorrectionReason('');
      await reloadList(); setHistory(await api<PublishedResult[]>(`/reviews/results/${corrected.id}/history`));
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function returnSubmittedForm() {
    const form = detail?.forms.find(item => item.id === returnFormId);
    if (!form) return;
    setBusy(true); setError('');
    try {
      await api(`/review-forms/${form.id}/return`, { method: 'POST', body: JSON.stringify({ expected_version: form.version, reason: returnReason.trim() }) });
      setReturnFormId(''); setReturnReason('');
      await reloadDetail(selectedId); await reloadList();
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function uploadImage(form: ReviewForm, file: File) {
    setBusy(true); setError('');
    try {
      const csrf = document.cookie.split('; ').find(value => value.startsWith('af_csrf='))?.slice('af_csrf='.length);
      const response = await fetch(`${env.apiBaseUrl}/review-forms/${form.id}/attachments`, { method: 'POST', credentials: 'include', headers: { 'Content-Type': file.type, ...(csrf ? { 'X-CSRF-Token': decodeURIComponent(csrf) } : {}) }, body: file });
      if (!response.ok) {
        const details = await response.json().catch(() => ({})) as { message?: string };
        throw new Error(details.message || `Upload failed (${response.status})`);
      }
      await reloadDetail(selectedId);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function createReviewCycle() {
    setBusy(true); setError('');
    try {
      const created = await api<{ cycle: { id: string }; unresolvedEmployeeIds: string[] }>('/review-cycles', { method: 'POST', body: JSON.stringify({ name: cycleName.trim(), template_id: templateId, employee_ids: [targetEmployeeId], ...cycleDates, timezone: 'Asia/Kolkata' }) });
      setCycleName(''); await reloadList();
      if (created.unresolvedEmployeeIds.length) setError(`Cycle created with unresolved reviewer for ${created.unresolvedEmployeeIds.join(', ')}. Admin action is required.`);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function createReviewTemplate() {
    setBusy(true); setError('');
    try {
      const parent = templates.find(item => item.id === templateId);
      if (!parent) throw new Error('Select a published template.');
      const created = await api<{ template: Template }>('/review-templates', { method: 'POST', body: JSON.stringify({
        name: templateName.trim(), target_role: parent.target_role, target_employee_id: targetEmployeeId,
        parent_template_id: templateId,
        metrics: templateMetrics.map(({ metric_key, title, rubric, field_type, max_score, weight, required, locked, sort_order }) => ({ metric_key, title, rubric, field_type, max_score, weight, required, locked, sort_order })),
      }) });
      const rows = await api<Template[]>('/review-templates');
      setTemplates(rows); setTemplateId(created.template.id);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function activateReviewCycle(cycleId: string) {
    setBusy(true); setError('');
    try { await api(`/review-cycles/${cycleId}/activate`, { method: 'POST' }); await reloadList(); }
    catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  async function downloadAttachment(attachmentId: string) {
    setBusy(true); setError('');
    try {
      const response = await fetch(`${env.apiBaseUrl}/attachments/${attachmentId}/download`, { credentials: 'include' });
      if (!response.ok) throw new Error(`Attachment download failed (${response.status})`);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a'); link.href = url; link.download = `review-attachment-${attachmentId}`; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) { setError(errorText(error)); }
    finally { setBusy(false); }
  }

  return <Card><CardContent><Stack spacing={2}>
    <Typography variant="h6">Reviews</Typography>
    {error && <Alert severity="error">{error}</Alert>}
    {(role === 'ADMIN' || role === 'MANAGER') && <Box sx={{ border: 1, borderColor: 'divider', p: 2 }}><Stack spacing={1}>
      <Typography variant="subtitle1">Create review cycle</Typography>
      <TextField label="Cycle name" value={cycleName} onChange={event => setCycleName(event.target.value)} />
      <TextField select label="Published template" value={templateId} onChange={event => setTemplateId(event.target.value)}>{templates.map(item => <MenuItem key={item.id} value={item.id}>{item.name} · {item.target_role}</MenuItem>)}</TextField>
      <TextField select label="Target employee" value={targetEmployeeId} onChange={event => setTargetEmployeeId(event.target.value)}><MenuItem value="">Select employee</MenuItem>{employees.filter(item => item.id !== employeeId && ['ACTIVE', 'NOT_INVITED'].includes(item.status)).map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField>
      <Typography variant="body2">Customize a template for the selected employee. Locked common metrics stay fixed.</Typography>
      <TextField label="Custom template name" value={templateName} onChange={event => setTemplateName(event.target.value)} />
      {templateMetrics.filter(metric => !metric.locked).map(metric => <Stack key={metric.id} direction={{ xs: 'column', sm: 'row' }} spacing={1}>
        <TextField label={`${metric.metric_key} title`} value={metric.title} onChange={event => setTemplateMetrics(current => current.map(row => row.id === metric.id ? { ...row, title: event.target.value } : row))} />
        <TextField label="Rubric" value={metric.rubric} onChange={event => setTemplateMetrics(current => current.map(row => row.id === metric.id ? { ...row, rubric: event.target.value } : row))} fullWidth />
      </Stack>)}
      <Button variant="outlined" disabled={busy || !targetEmployeeId || !templateName.trim() || !templateMetrics.length} onClick={createReviewTemplate}>Publish custom template</Button>
      {(['period_start', 'period_end', 'submission_start', 'submission_deadline', 'reviewer_deadline', 'approval_deadline'] as const).map(field => <TextField key={field} label={field.replaceAll('_', ' ')} type="date" value={cycleDates[field]} onChange={event => setCycleDates(current => ({ ...current, [field]: event.target.value }))} slotProps={{ inputLabel: { shrink: true } }} />)}
      <Button variant="outlined" disabled={busy || !cycleName.trim() || !targetEmployeeId || !templateId || Object.values(cycleDates).some(value => !value)} onClick={createReviewCycle}>Create cycle</Button>
    </Stack></Box>}
    {cycles.length > 0 && <Stack spacing={2}>
      <Typography variant="subtitle1">Review cycle progress</Typography>
      {[...cycles].sort((left, right) => right.period_end.localeCompare(left.period_end)).map(cycle => {
        const active = assignments.filter(item => item.cycle_id === cycle.id && item.state !== 'REPLACED');
        const selfSubmitted = active.filter(item => ['SELF_SUBMITTED', 'MANAGER_SUBMITTED', 'PUBLISHED'].includes(item.state)).length;
        const managerSubmitted = active.filter(item => ['MANAGER_SUBMITTED', 'PUBLISHED'].includes(item.state)).length;
        const results = published.filter(item => item.cycle_id === cycle.id && item.published_at);
        const latest = new Map<string, PublishedResult>();
        for (const item of results) {
          if ((latest.get(item.employee_id)?.result_version ?? 0) < item.result_version) latest.set(item.employee_id, item);
        }
        const percentage = active.length ? Math.round(100 * managerSubmitted / active.length) : 0;
        const mean = latest.size ? [...latest.values()].reduce((sum, item) => sum + Number(item.final_score), 0) / latest.size : null;
        return <Stack key={cycle.id} spacing={0.75}>
          <Typography variant="subtitle2">{cycle.name} &middot; {cycle.state}</Typography>
          <Typography variant="body2" color="text.secondary">{cycle.period_start} to {cycle.period_end}</Typography>
          {active.length > 0 ? <>
            <Typography variant="body2">Self-reviews {selfSubmitted}/{active.length} &middot; Manager reviews {managerSubmitted}/{active.length} &middot; Results published {active.filter(item => item.state === 'PUBLISHED').length}/{active.length} assignments</Typography>
            <LinearProgress variant="determinate" value={percentage} aria-label={`${cycle.name} manager review completion`} />
          </> : <Typography variant="body2">No assignments in your scope.</Typography>}
          {mean !== null && <Typography variant="body2">Average published rating {mean.toFixed(2)} / {cycle.common_scale} ({latest.size} {latest.size === 1 ? 'employee' : 'employees'})</Typography>}
          {cycle.state === 'SCHEDULED' && (role === 'ADMIN' || role === 'MANAGER') && <Box><Button size="small" disabled={busy} onClick={() => activateReviewCycle(cycle.id)}>Activate when due</Button></Box>}
        </Stack>;
      })}
    </Stack>}
    {role === 'ADMIN' && cycles.length > 0 && <Box><Stack spacing={1}><Typography variant="subtitle1">Reviewer exceptions</Typography><TextField select label="Cycle for exceptions" value={exceptionCycleId} onChange={event => loadExceptions(event.target.value)}><MenuItem value="">Select cycle</MenuItem>{cycles.map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField>{exceptions.map(item => <Stack key={item.id} direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems="center"><Typography variant="body2">{employees.find(row => row.id === item.employee_id)?.name || item.employee_id}: {item.reason} ({item.state})</Typography>{item.state === 'UNRESOLVED' && <Button size="small" onClick={() => { setSelectedExceptionId(item.id); setExceptionReviewerId(''); setExceptionProjectId(''); setExceptionReason(''); }}>Resolve</Button>}</Stack>)}{selectedExceptionId && <Stack spacing={1}><TextField select label="Reviewer" value={exceptionReviewerId} onChange={event => setExceptionReviewerId(event.target.value)}><MenuItem value="">Select manager</MenuItem>{employees.filter(item => item.role === 'MANAGER' && item.status === 'ACTIVE' && item.id !== exceptions.find(row => row.id === selectedExceptionId)?.employee_id).map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField><TextField select label="Review project scope" value={exceptionProjectId} onChange={event => setExceptionProjectId(event.target.value)}><MenuItem value="">Select project</MenuItem>{scopeProjects.map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField><TextField label="Reason for override" value={exceptionReason} onChange={event => setExceptionReason(event.target.value)} multiline /><Button disabled={busy || !exceptionReviewerId || !exceptionProjectId || exceptionReason.trim().length < 5} onClick={resolveException}>Assign reviewer</Button></Stack>}</Stack></Box>}
    {role === 'ADMIN' && cycles.length > 0 && <Stack spacing={1}><Typography variant="subtitle1">Export whole cycle</Typography><TextField select label="Cycle to export" value={exportCycleId} onChange={event => setExportCycleId(event.target.value)}><MenuItem value="">Select cycle</MenuItem>{cycles.map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField><Stack direction="row" spacing={1}>{(['pdf', 'docx', 'xlsx'] as const).map(format => <Button key={format} size="small" disabled={busy || !exportCycleId} onClick={() => downloadReview(exportCycleId, format, 'review_cycle')}>Download {format.toUpperCase()}</Button>)}</Stack></Stack>}
    {assignments.length === 0 ? <Typography>No assigned reviews.</Typography> : <TextField select label="Review assignment" value={selectedId} onChange={event => { setSelectedId(event.target.value); setResult(null); setDraft(null); }}>
      {assignments.map(item => <MenuItem key={item.id} value={item.id}>{item.id} · {item.state}</MenuItem>)}
    </TextField>}
    {published.length > 0 && <Box><Typography variant="subtitle1">Published results</Typography>{published.map(item => <Stack key={item.id} direction={{ xs: 'column', sm: 'row' }} spacing={1} alignItems="center">
      <Typography>{item.cycle_id} · {item.employee_id} · final {item.final_score}</Typography>
      {(['pdf', 'docx', 'xlsx'] as const).map(format => <Button key={format} size="small" disabled={busy} onClick={() => downloadReview(item.id, format)}>Download {format.toUpperCase()}</Button>)}
      <Button size="small" disabled={busy} onClick={() => showHistory(item.id)}>History</Button>
      {role === 'ADMIN' && item.published_at && <Button size="small" disabled={busy} onClick={() => { setCorrectionTargetId(item.id); setCorrectionScore(String(item.final_score)); setCorrectionReason(''); }}>Correct</Button>}
    </Stack>)}
      {history.length > 0 && <Stack spacing={0.5} sx={{ mt: 1 }}><Typography variant="body2">Result history</Typography>{history.map(item => <Typography key={item.id} variant="body2">Version {item.result_version}: {item.final_score}{item.correction_reason ? ` - ${item.correction_reason}` : ''}</Typography>)}</Stack>}
      {role === 'ADMIN' && correctionTargetId && <Stack spacing={1} sx={{ mt: 1 }}><Typography variant="body2">Correct published result {correctionTargetId}</Typography><TextField label="Corrected final score" type="number" value={correctionScore} onChange={event => setCorrectionScore(event.target.value)} /><TextField label="Correction reason" value={correctionReason} onChange={event => setCorrectionReason(event.target.value)} multiline /><Stack direction="row" spacing={1}><Button disabled={busy || correctionScore === '' || correctionReason.trim().length < 5} onClick={correctReview}>Publish correction</Button><Button disabled={busy} onClick={() => setCorrectionTargetId('')}>Cancel</Button></Stack></Stack>}
    </Box>}
    {detail && <>
      <Typography>{detail.cycle.name}: {detail.cycle.period_start} to {detail.cycle.period_end}</Typography>
      <ReviewComparison detail={detail} />
      <Typography variant="subtitle1">Period evidence</Typography>
      {evidence.map(item => <Typography variant="body2" key={item.id} id={`review-evidence-${item.id}`} tabIndex={-1}>{item.id} · {item.summary}</Typography>)}
      {evidence.length === 0 && <Typography variant="body2">No permitted evidence in this period.</Typography>}
      {detail.forms.map(form => <Box key={form.id} sx={{ borderTop: 1, borderColor: 'divider', pt: 2 }}><Stack spacing={2}>
        <Typography variant="subtitle1">{form.form_type} form · {form.state}</Typography>
        {role === 'ADMIN' && form.state === 'SUBMITTED' && detail.cycle.state === 'ACTIVE' && detail.assignment.state !== 'REPLACED' && !published.some(item => item.cycle_id === detail.cycle.id && item.employee_id === detail.assignment.employee_id) && <Button size="small" disabled={busy} onClick={() => { setReturnFormId(form.id); setReturnReason(''); }}>Return for correction</Button>}
        {returnFormId === form.id && <Stack spacing={1}><TextField label="Correction request" value={returnReason} onChange={event => setReturnReason(event.target.value)} multiline /><Stack direction="row" spacing={1}><Button disabled={busy || returnReason.trim().length < 5} onClick={returnSubmittedForm}>Return form</Button><Button disabled={busy} onClick={() => setReturnFormId('')}>Cancel</Button></Stack></Stack>}
        {detail.metrics.map(metric => {
          const key = `${form.id}:${metric.id}`;
          const value = edits[key] || emptyField;
          const editable = form.author_id === employeeId && form.state === 'DRAFT' && detail.cycle.state === 'ACTIVE' && detail.assignment.state !== 'REPLACED';
          return <Stack key={key} spacing={1} sx={{ pl: 1 }}>
            <Typography variant="body2">{metric.title} · weight {metric.weight}% · scale 0–{metric.max_score}{metric.required ? ' · required' : ''}</Typography>
            <TextField label="Response" value={value.text} onChange={event => edit(key, 'text', event.target.value)} disabled={!editable} multiline minRows={2} />
            <TextField label="Human score" type="number" value={value.score} onChange={event => edit(key, 'score', event.target.value)} disabled={!editable} inputProps={{ min: 0, max: metric.max_score }} />
            {editable && <Autocomplete
              multiple
              size="small"
              options={evidence}
              value={evidence.filter(item => (value.evidenceIds ?? form.responses.find(row => row.metric_id === metric.id)?.evidence_ids ?? []).includes(item.id))}
              getOptionLabel={item => `${item.occurred_at.slice(0, 10)} - ${item.summary}`}
              isOptionEqualToValue={(option, item) => option.id === item.id}
              onChange={(_, items) => setEdits(current => ({ ...current, [key]: { ...(current[key] || emptyField), evidenceIds: items.map(item => item.id) } }))}
              renderInput={params => <TextField {...params} label={`Link evidence for ${metric.title}`} />}
            />}
            {!editable && form.responses.find(row => row.metric_id === metric.id)?.evidence_ids?.map(id => <Box key={id}><Button size="small" onClick={() => openEvidence(id)}>Open evidence {id}</Button></Box>)}
            <TextField label="Rationale" value={value.rationale} onChange={event => edit(key, 'rationale', event.target.value)} disabled={!editable} />
            <Stack direction="row" spacing={1}>
              {editable && <Button size="small" disabled={busy} onClick={() => save(form, metric)}>Save field</Button>}
              <Button size="small" disabled={busy} onClick={() => suggest(metric)}>Evidence draft</Button>
            </Stack>
          </Stack>;
        })}
        {form.author_id === employeeId && form.state === 'DRAFT' && detail.cycle.state === 'ACTIVE' && detail.assignment.state !== 'REPLACED' && <Button variant="contained" disabled={busy} onClick={() => submit(form)}>Submit {form.form_type.toLowerCase()} form</Button>}
        {form.author_id === employeeId && form.state === 'DRAFT' && detail.cycle.state === 'ACTIVE' && detail.assignment.state !== 'REPLACED' && <Box component="label">Attach PNG/JPEG evidence (2 MB max)<input type="file" accept="image/png,image/jpeg" onChange={event => { const file = event.target.files?.[0]; if (file) uploadImage(form, file); }} /></Box>}
        {form.attachments.map(item => <Button key={item.id} size="small" disabled={busy} onClick={() => downloadAttachment(item.id)}>Download image · {item.scan_status}</Button>)}
      </Stack></Box>)}
      {draft && <Alert severity="info">
        <Typography variant="subtitle2">{draft.title}</Typography>
        <Typography variant="body2">{draft.text}</Typography>
        {draft.citationIds.map(id => <Button key={id} size="small" onClick={() => openEvidence(id)}>Evidence {id}</Button>)}
      </Alert>}
      {role === 'ADMIN' && !['REPLACED', 'PUBLISHED'].includes(detail.assignment.state) && <Stack spacing={1}>
        <Typography variant="subtitle1">Replace unavailable reviewer</Typography>
        <TextField select label="Replacement manager" value={replacementReviewerId} onChange={event => setReplacementReviewerId(event.target.value)}><MenuItem value="">Select manager</MenuItem>{employees.filter(item => item.status === 'ACTIVE' && item.role === 'MANAGER' && item.id !== detail.assignment.employee_id && item.id !== detail.assignment.reviewer_id).map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField>
        <TextField label="Reason for reassignment" value={reassignmentReason} onChange={event => setReassignmentReason(event.target.value)} />
        <Button variant="outlined" disabled={busy || !replacementReviewerId || reassignmentReason.trim().length < 5} onClick={reassign}>Reassign reviewer</Button>
      </Stack>}
      {role === 'ADMIN' && !result && detail.assignment.state !== 'REPLACED' && <Stack spacing={1}>
        <Typography variant="subtitle1">Human approval</Typography>
        <TextField label="Final score" type="number" value={finalScore} onChange={event => setFinalScore(event.target.value)} />
        <TextField label="Approval rationale" value={approvalReason} onChange={event => setApprovalReason(event.target.value)} />
        <Button variant="outlined" disabled={busy || !finalScore || !approvalReason.trim()} onClick={approve}>Approve result</Button>
      </Stack>}
      {result && <Alert severity={result.published_at ? 'success' : 'info'}>Final human score {result.final_score}; computed manager score {result.consolidated_manager_score}. {result.published_at ? 'Published' : 'Awaiting publication'}</Alert>}
      {role === 'ADMIN' && result && !result.published_at && <Button variant="contained" disabled={busy} onClick={publish}>Publish to employee</Button>}
    </>}
  </Stack></CardContent></Card>;
}
