import { Alert, Button, Checkbox, Dialog, DialogContent, DialogTitle, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { ApiError, api, downloadFile, write } from '../api/client';
import { display, Feedback, Panel, Status, useChange, useList, useRecord } from './native';
import { defaultScoring, responseText, type NativeReview, type ReviewAnswers, type ReviewEvidence, type ReviewQuestion, type ReviewScores, type ReviewSubmission, type ReviewValue, type StoredReviewFile } from './reviewTypes';

function evidenceUrl(reviewId: string, assignmentId?: string, evidenceId?: string) {
  return `/reviews/${reviewId}/evidence${evidenceId ? `/${evidenceId}` : ''}${assignmentId ? `?assignment_id=${assignmentId}` : ''}`;
}

function EvidenceDescription({ evidence }: { evidence: ReviewEvidence }) {
  return <Stack spacing={0.5}>
    {evidence.summary && <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{evidence.summary}</Typography>}
    <Typography variant="body2" color="text.secondary">
      {evidence.source_kind ? display(evidence.source_kind) : 'Evidence'} · revision {evidence.revision}{evidence.occurred_at && ` · ${new Date(evidence.occurred_at).toLocaleDateString()}`}
    </Typography>
    {evidence.source_id && <Typography variant="caption" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>Source {evidence.source_id}</Typography>}
  </Stack>;
}

export function EvidenceLinks({ reviewId, assignmentId, evidence }: { reviewId: string; assignmentId?: string; evidence?: ReviewEvidence[] }) {
  const [selected, setSelected] = useState<ReviewEvidence>();
  const detail = useRecord<ReviewEvidence>(evidenceUrl(reviewId, assignmentId, selected?.id), !!selected);
  if (!evidence?.length) return null;
  return <Stack spacing={1}>
    {evidence.map(item => <Stack key={item.id} spacing={0.5} alignItems="flex-start">
      <EvidenceDescription evidence={item} />
      <Button size="small" onClick={() => setSelected(item)}>Inspect evidence</Button>
    </Stack>)}
    <Dialog open={!!selected} onClose={() => setSelected(undefined)} fullWidth maxWidth="sm">
      <DialogTitle>Evidence source</DialogTitle>
      <DialogContent>
        <Feedback loading={!!selected && detail.isPending} error={detail.error}>
          {(detail.data || selected) && <EvidenceDescription evidence={detail.data ?? selected!} />}
        </Feedback>
        <Button onClick={() => setSelected(undefined)}>Close</Button>
      </DialogContent>
    </Dialog>
  </Stack>;
}

function EvidencePicker({ reviewId, assignmentId, code, selected, onSelect, onUseDraft }: {
  reviewId: string; assignmentId?: string; code: string; selected: string[];
  onSelect: (ids: string[]) => void; onUseDraft?: (text: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [suggestion, setSuggestion] = useState<{ text: string; evidence: ReviewEvidence[] }>();
  const records = useList<ReviewEvidence>(evidenceUrl(reviewId, assignmentId), open);
  const draft = useChange();
  return <Stack spacing={1}>
    <Button size="small" onClick={() => setOpen(current => !current)} sx={{ alignSelf: 'flex-start' }}>
      {open ? 'Hide available evidence' : selected.length ? `Evidence linked (${selected.length})` : 'Link evidence'}
    </Button>
    {open && <Feedback error={records.error} loading={records.isPending}>
      {records.data?.length ? records.data.map(item => <FormControlLabel key={item.id} label={<EvidenceDescription evidence={item} />}
        control={<Checkbox checked={selected.includes(item.id)} disabled={selected.length >= 10 && !selected.includes(item.id)}
          onChange={event => {
            setSuggestion(undefined);
            onSelect(event.target.checked ? [...selected, item.id] : selected.filter(id => id !== item.id));
          }} />} />) : <Typography variant="body2">No eligible evidence for this review.</Typography>}
      {!!selected.length && onUseDraft && <Button size="small" onClick={() => draft.mutate(async () => {
        setSuggestion(await write(`/reviews/${reviewId}/draft-suggestion`, 'POST', { question_code: code, evidence_ids: selected, assignment_id: assignmentId }));
      })} disabled={draft.isPending} sx={{ alignSelf: 'flex-start' }}>Draft from selected evidence</Button>}
      {draft.error && <Alert severity="error">{draft.error.message}</Alert>}
      {suggestion && <Stack spacing={1} sx={{ borderLeft: 2, borderColor: 'divider', pl: 2 }}>
        <Typography variant="subtitle2">Suggested response</Typography>
        <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{suggestion.text}</Typography>
        <EvidenceLinks reviewId={reviewId} assignmentId={assignmentId} evidence={suggestion.evidence} />
        <Button size="small" onClick={() => { onUseDraft?.(suggestion.text); setSuggestion(undefined); }} sx={{ alignSelf: 'flex-start' }}>Use draft in response</Button>
      </Stack>}
    </Feedback>}
  </Stack>;
}

function AnswerField({ question, value, onChange }: { question: ReviewQuestion; value: ReviewValue | undefined; onChange: (value: ReviewValue | undefined) => void }) {
  const inputValue = value ?? '';
  const kind = question.kind ?? 'text';
  return <Stack spacing={0.5} sx={{ flex: 1 }}>
    {kind === 'choice'
      ? <TextField select label={question.prompt} value={inputValue} fullWidth required={question.required && value !== null} disabled={value === null}
        onChange={event => onChange(event.target.value || undefined)}>
        <MenuItem value="">Select a response</MenuItem>{question.options?.map(option => <MenuItem key={option} value={option}>{option}</MenuItem>)}
      </TextField>
      : <TextField label={question.prompt} value={inputValue} required={question.required && value !== null} fullWidth disabled={value === null}
        multiline={kind === 'text'} type={kind === 'number' ? 'number' : undefined}
        slotProps={kind === 'number' ? { htmlInput: { step: 'any', min: question.minimum, max: question.maximum } } : undefined}
        onChange={event => onChange(event.target.value === '' ? undefined : kind === 'number' ? Number(event.target.value) : event.target.value)} />}
    {question.allow_na && <FormControlLabel label="Not applicable" control={<Checkbox checked={value === null} onChange={event => onChange(event.target.checked ? null : undefined)} />} />}
  </Stack>;
}

function setValue<T>(rows: Record<string, T>, code: string, value: T | undefined) {
  const next = { ...rows };
  if (value === undefined) delete next[code];
  else next[code] = value;
  return next;
}

export function SubmissionForm({ review, title, path, method, kind, previous }: {
  review: NativeReview; title: string; path: string; method: string;
  kind: 'self' | 'feedback' | 'formal'; previous?: ReviewSubmission;
}) {
  const questions = review.definition.questions;
  const policy = review.definition.scoring ?? defaultScoring;
  const [answers, setAnswers] = useState<ReviewAnswers>(previous?.answers as ReviewAnswers ?? {});
  const [scores, setScores] = useState<ReviewScores>(previous?.scores as ReviewScores ?? {});
  const [evidence, setEvidence] = useState<Record<string, string[]>>(
    Object.fromEntries(Object.entries(previous?.evidence ?? {}).map(([code, refs]) => [code, refs.map(item => item.id)])),
  );
  const [version, setVersion] = useState(previous?.version);
  const [saved, setSaved] = useState<'draft' | 'submitted'>();
  const change = useChange();
  const queries = useQueryClient();
  const assignmentId = kind === 'feedback' ? previous?.id : undefined;
  const stale = version !== undefined && previous?.version !== undefined && version < previous.version;
  function restoreSaved() {
    setAnswers(previous?.answers as ReviewAnswers ?? {});
    setScores(previous?.scores as ReviewScores ?? {});
    setEvidence(Object.fromEntries(Object.entries(previous?.evidence ?? {}).map(([code, refs]) => [code, refs.map(item => item.id)])));
    setVersion(previous?.version);
    setSaved(undefined);
    change.reset();
  }
  function save(draft: boolean) {
    change.mutate(async () => {
      try {
        const result = await write<ReviewSubmission>(path, method, {
          answers, scores: kind === 'formal' || policy.mode === 'manager_average' ? scores : {}, draft, evidence_ids: evidence, version,
        });
        setVersion(result.version);
        setSaved(draft ? 'draft' : 'submitted');
      } catch (error) {
        if (error instanceof ApiError && error.status === 409) {
          await queries.invalidateQueries({ queryKey: [`/reviews/${review.id}`] });
        }
        throw error;
      }
    });
  }
  return <Panel title={title}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {stale && <Alert severity="warning" action={<Button onClick={restoreSaved}>Load saved response</Button>}>The saved response changed since you opened this form.</Alert>}
    {change.isSuccess && !stale && <Alert severity="success">{saved === 'draft' ? 'Draft saved.' : 'Response submitted.'}</Alert>}
    {previous?.rationale && previous.state === 'draft' && <Alert severity="info">{previous.rationale}</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => { event.preventDefault(); save(false); }}>
      {questions.map((question, index) => <Stack key={question.code} spacing={1}>
        {question.section && question.section !== questions[index - 1]?.section &&
          <Typography variant="subtitle2" component="h3">{question.section}</Typography>}
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
          <AnswerField question={question} value={answers[question.code]} onChange={value => setAnswers(current => setValue(current, question.code, value))} />
          {question.scored && (kind === 'formal' || policy.mode === 'manager_average') && <Stack spacing={0.5} sx={{ minWidth: 130 }}>
            <TextField label={`Score for ${question.code}`} type="number" value={scores[question.code] ?? ''} disabled={scores[question.code] === null}
              required={kind === 'formal' && policy.mode === 'admin' && question.required && scores[question.code] !== null}
              onChange={event => setScores(current => setValue<number | null>(current, question.code, event.target.value === '' ? undefined : Number(event.target.value)))}
              slotProps={{ htmlInput: { min: policy.min, max: policy.max, step: 'any' } }} />
            {question.allow_na && <FormControlLabel label="Score not applicable" control={<Checkbox checked={scores[question.code] === null}
              onChange={event => setScores(current => setValue<number | null>(current, question.code, event.target.checked ? null : undefined))} />} />}
          </Stack>}
        </Stack>
        <EvidencePicker reviewId={review.id} assignmentId={assignmentId} code={question.code} selected={evidence[question.code] ?? []}
          onSelect={ids => setEvidence(current => setValue(current, question.code, ids.length ? ids : undefined))}
          onUseDraft={!question.kind || question.kind === 'text' ? text => setAnswers(current => setValue<ReviewValue>(current, question.code, text)) : undefined} />
      </Stack>)}
      <Stack direction="row" gap={1} flexWrap="wrap">
        <Button type="button" disabled={change.isPending || stale} onClick={() => save(true)}>Save draft</Button>
        <Button type="submit" variant="contained" disabled={change.isPending || stale}>Submit response</Button>
      </Stack>
    </Stack>
  </Panel>;
}

function Files({ review, submission, upload }: { review: NativeReview; submission: ReviewSubmission; upload: boolean }) {
  const path = `/reviews/${review.id}/submissions/${submission.id}/attachments`;
  const files = useRecord<StoredReviewFile[]>(path);
  const change = useChange();
  return <Stack spacing={1} alignItems="flex-start">
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {files.error && <Alert severity="error">{files.error.message}</Alert>}
    {files.data?.map(file => <Button key={file.id} onClick={() => change.mutate(() => downloadFile(file.id, file.filename))}>Download {file.filename}</Button>)}
    {upload && <Button component="label" variant="outlined" disabled={change.isPending}>
      Upload PNG or JPEG
      <input type="file" hidden accept="image/png,image/jpeg" onChange={event => {
        const file = event.target.files?.[0];
        event.target.value = '';
        if (file) change.mutate(() => api(path, { method: 'POST', headers: { 'Content-Type': file.type }, body: file }));
      }} />
    </Button>}
  </Stack>;
}

export function SubmissionHistory({ review, submission, title, upload }: { review: NativeReview; submission: ReviewSubmission; title: string; upload: boolean }) {
  const answers = submission.answers as ReviewAnswers;
  const scores = submission.scores as ReviewScores;
  const showing = review.definition.questions.filter(question => Object.hasOwn(answers, question.code) || Object.hasOwn(scores, question.code) || submission.evidence?.[question.code]?.length);
  return <Panel title={title}>
    <Stack direction="row" gap={1}>
      <Status value={submission.state} />
      {submission.submitted_at && <Typography variant="body2" color="text.secondary">{new Date(submission.submitted_at).toLocaleString()}</Typography>}
    </Stack>
    {submission.rationale && <Typography variant="body2">{submission.rationale}</Typography>}
    {showing.map(question => <div className="data-row" key={question.code}>
      <Stack spacing={1}>
        <Typography variant="subtitle2">{question.prompt}</Typography>
        {Object.hasOwn(answers, question.code) && <Typography sx={{ whiteSpace: 'pre-wrap' }}>{responseText(answers[question.code])}</Typography>}
        <EvidenceLinks reviewId={review.id} assignmentId={submission.kind === 'feedback' ? submission.id : undefined} evidence={submission.evidence?.[question.code]} />
      </Stack>
      {Object.hasOwn(scores, question.code) && <Typography>{responseText(scores[question.code])}</Typography>}
    </div>)}
    <Files review={review} submission={submission} upload={upload} />
  </Panel>;
}
