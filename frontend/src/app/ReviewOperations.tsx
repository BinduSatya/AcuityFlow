import { Alert, Button, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { downloadFile, write } from '../api/client';
import { display, Feedback, Panel, Status, useChange, useRecord } from './native';
import { EvidenceLinks } from './ReviewResponses';
import { defaultScoring, responseText, type NativeReview, type PublicationScores, type ReviewPublication, type ReviewGoalSnapshot, type ReviewSubmission, type ReviewSummary, type StoredReviewFile } from './reviewTypes';

export const stageLabels: Record<string, string> = {
  self: 'Self-review', feedback: 'Manager feedback', formal: 'Formal review', acknowledgment: 'Employee acknowledgment', completed: 'Completed',
};

function assignmentLabel(submission: ReviewSubmission) {
  return [submission.project_name, submission.assignee_name].filter(Boolean).join(' · ') || 'Manager feedback';
}

type WorkflowAction = 'extend' | 'waive_self' | 'waive_feedback' | 'assign_reviewer' | 'return_self' | 'return_feedback';
type ReviewerOption = { project_id: string; project_name: string; assignee_id: string; assignee_name: string };
const actionLabels: Record<WorkflowAction, string> = {
  extend: 'Extend a deadline', waive_self: 'Waive self-review', waive_feedback: 'Waive feedback',
  assign_reviewer: 'Assign or replace a reviewer', return_self: 'Return self-review for correction', return_feedback: 'Return or reopen feedback',
};

export function ReviewWorkflow({ review }: { review: NativeReview }) {
  const [action, setAction] = useState<WorkflowAction>();
  const [stage, setStage] = useState('feedback');
  const [deadline, setDeadline] = useState('');
  const [reason, setReason] = useState('');
  const [assignment, setAssignment] = useState('');
  const [submissionId, setSubmissionId] = useState('');
  const options = useRecord<ReviewerOption[]>(`/reviews/${review.id}/reviewer-options`, action === 'assign_reviewer');
  const mutation = useChange();
  const feedback = review.submissions.filter(submission => submission.kind === 'feedback');
  const canReturnSelf = review.self_status === 'submitted';
  const actions: WorkflowAction[] = ['extend', 'assign_reviewer'];
  if (!canReturnSelf && review.self_status !== 'waived') actions.push('waive_self');
  if ((review.missing_reviewer && !review.feedback_waived) || feedback.some(row => row.state === 'draft')) actions.push('waive_feedback');
  if (canReturnSelf) actions.push('return_self');
  if (feedback.some(row => ['submitted', 'waived'].includes(row.state))) actions.push('return_feedback');
  const activeAction = action && actions.includes(action) ? action : undefined;
  const feedbackOptions = feedback.filter(row =>
    (activeAction === 'return_feedback' && ['submitted', 'waived'].includes(row.state)) ||
    ((activeAction === 'waive_feedback' || activeAction === 'assign_reviewer') && row.state === 'draft'),
  );
  const acceptsMissingWaiver = activeAction === 'waive_feedback' && review.missing_reviewer && !review.feedback_waived;
  const requiresSubmission = activeAction === 'return_feedback' || (activeAction === 'waive_feedback' && !acceptsMissingWaiver);
  const needsFeedback = activeAction === 'assign_reviewer' || activeAction === 'waive_feedback' || activeAction === 'return_feedback';
  const selectedSubmission = feedbackOptions.some(row => row.id === submissionId) ? submissionId : '';
  const replaced = feedbackOptions.find(row => row.id === selectedSubmission);
  const eligible = options.data?.filter(option => (!replaced || option.project_id === replaced.project_id) &&
    !feedback.some(row => row.state !== 'superseded' && row.project_id === option.project_id && row.assignee_id === option.assignee_id));
  const reviewer = eligible?.find(row => `${row.project_id}:${row.assignee_id}` === assignment);

  return <Panel title="Review workflow">
    {mutation.error && <Alert severity="error">{mutation.error.message}</Alert>}
    {mutation.isSuccess && <Alert severity="success">Workflow updated.</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => {
      event.preventDefault();
      mutation.mutate(async () => {
        await write(`/reviews/${review.id}/workflow`, 'POST', {
          version: review.version, action: activeAction, reason: reason.trim(),
          ...(activeAction === 'extend' && { stage, deadline: new Date(deadline).toISOString() }),
          ...(activeAction === 'assign_reviewer' && { project_id: reviewer?.project_id, assignee_id: reviewer?.assignee_id }),
          ...(needsFeedback && selectedSubmission && { submission_id: selectedSubmission }),
        });
        setAction(undefined); setReason(''); setDeadline(''); setSubmissionId(''); setAssignment('');
      });
    }}>
      <TextField select label="Workflow action" value={activeAction ?? ''} sx={{ maxWidth: 370 }} onChange={event => {
        setAction(event.target.value as WorkflowAction || undefined); setSubmissionId(''); setAssignment('');
      }}>
        <MenuItem value="">Select an action</MenuItem>{actions.map(value => <MenuItem key={value} value={value}>{actionLabels[value]}</MenuItem>)}
      </TextField>
      {activeAction === 'extend' && <Stack direction={{ xs: 'column', sm: 'row' }} gap={2}>
        <TextField select label="Deadline stage" value={stage} onChange={event => setStage(event.target.value)} sx={{ minWidth: 185 }}>
          {['self', 'feedback', 'formal'].map(value => <MenuItem key={value} value={value}>{stageLabels[value]}</MenuItem>)}
        </TextField>
        <TextField type="datetime-local" label="New deadline" value={deadline} onChange={event => setDeadline(event.target.value)}
          required slotProps={{ inputLabel: { shrink: true } }} />
      </Stack>}
      {needsFeedback && (feedbackOptions.length > 0 || requiresSubmission) && <TextField select label="Feedback assignment" value={selectedSubmission}
        onChange={event => { setSubmissionId(event.target.value); setAssignment(''); }} required={requiresSubmission}>
        <MenuItem value="">{activeAction === 'assign_reviewer' ? 'Add a new assignment' : acceptsMissingWaiver ? 'Waive missing reviewer' : 'Select an assignment'}</MenuItem>
        {feedbackOptions.map(row => <MenuItem key={row.id} value={row.id}>{assignmentLabel(row)}</MenuItem>)}
      </TextField>}
      {activeAction === 'assign_reviewer' && <Feedback error={options.error} loading={options.isPending}>
        {eligible?.length ? <TextField select label="Reviewer and project" value={assignment} required onChange={event => setAssignment(event.target.value)}>
          <MenuItem value="">Select a reviewer</MenuItem>
          {eligible.map(option => {
            const key = `${option.project_id}:${option.assignee_id}`;
            return <MenuItem key={key} value={key}>{option.assignee_name} · {option.project_name}</MenuItem>;
          })}
        </TextField> : <Alert severity="warning">No eligible project managers are available for this employee.</Alert>}
      </Feedback>}
      {activeAction && <>
        <TextField label="Reason for change" value={reason} onChange={event => setReason(event.target.value)} required multiline />
        <Button type="submit" variant="contained" sx={{ alignSelf: 'flex-start' }}
          disabled={mutation.isPending || !reason.trim() || (activeAction === 'extend' && !deadline) ||
            (activeAction === 'assign_reviewer' && !reviewer) || (requiresSubmission && !selectedSubmission)}>Update workflow</Button>
      </>}
    </Stack>
  </Panel>;
}

function ExportFormat({ value, change }: { value: string; change: (format: string) => void }) {
  return <TextField select size="small" label="File type" value={value} onChange={event => change(event.target.value)} sx={{ minWidth: 115 }}>
    <MenuItem value="pdf">PDF</MenuItem><MenuItem value="docx">DOCX</MenuItem><MenuItem value="xlsx">XLSX</MenuItem>
  </TextField>;
}

export function CycleExport({ cycle, reviews }: { cycle: string; reviews: ReviewSummary[] }) {
  const [format, setFormat] = useState('xlsx');
  const change = useChange();
  return <Stack spacing={1}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack direction="row" gap={1} flexWrap="wrap">
      <ExportFormat value={format} change={setFormat} />
      <Button disabled={change.isPending || !reviews.some(review => review.state === 'published')} onClick={() => change.mutate(async () => {
        const file = await write<StoredReviewFile>(`/review-cycles/${cycle}/exports`, 'POST', {
          format, review_ids: reviews.filter(review => review.state === 'published').map(review => review.id),
        });
        await downloadFile(file.id, file.filename);
      })}>Download filtered cycle results</Button>
    </Stack>
  </Stack>;
}

export function PublishForm({ review, formal, hasPublication }: { review: NativeReview; formal?: ReviewSubmission; hasPublication: boolean }) {
  const [reason, setReason] = useState('');
  const change = useChange();
  return <Panel title={hasPublication ? 'Publish a correction' : 'Publish review'}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {!review.can_publish && <Alert severity="info">Complete the required review stages before publishing.</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => {
      event.preventDefault();
      if (!formal || !review.can_publish) return;
      change.mutate(async () => {
        await write(`/reviews/${review.id}/publications`, 'POST', { version: review.version, formal_submission_id: formal.id, rationale: reason.trim() });
        setReason('');
      });
    }}>
      {!!formal && <Typography variant="body2">Formal review revision {formal.revision}</Typography>}
      <TextField label="Publication rationale" value={reason} onChange={event => setReason(event.target.value)} required />
      <Button type="submit" variant="contained" sx={{ alignSelf: 'flex-start' }} disabled={!formal || !review.can_publish || !reason.trim() || change.isPending}>
        Publish revision
      </Button>
    </Stack>
  </Panel>;
}

export function Publication({ review, submission, employee, highlighted }: { review: NativeReview; submission: ReviewSubmission; employee: boolean; highlighted: boolean }) {
  const [format, setFormat] = useState('pdf');
  const change = useChange();
  const acknowledgment = useChange();
  const result = submission.answers as ReviewPublication;
  const scores = submission.scores as PublicationScores;
  const scoring = scores.scoring ?? review.definition.scoring ?? defaultScoring;
  const acknowledged = review.acknowledged_publication_ids?.includes(submission.id) || acknowledgment.isSuccess;
  const latest = submission.revision === Math.max(...review.submissions.filter(row => row.kind === 'publication').map(row => row.revision));
  return <section id={`review-publication-${submission.id}`} aria-label={`Publication revision ${submission.revision}`}>
    <Panel title={`Publication · revision ${submission.revision}`}>
      {highlighted && <Typography variant="subtitle2">Linked publication</Typography>}
      {change.error && <Alert severity="error">{change.error.message}</Alert>}
      {acknowledgment.error && <Alert severity="error">{acknowledgment.error.message}</Alert>}
      {submission.submitted_at && <Typography variant="body2">Evaluator sign-off · {new Date(submission.submitted_at).toLocaleString()}</Typography>}
      {acknowledged && <Status value="acknowledged" />}
      {result.rationale && <Typography sx={{ whiteSpace: 'pre-wrap' }}>{result.rationale}</Typography>}
      {scores.weighted_score != null && <Typography>Weighted score · {scores.weighted_score.toLocaleString(undefined, { maximumFractionDigits: 2 })} / {scoring.max}{scores.rating_band && ` · ${scores.rating_band}`}</Typography>}
      {review.definition.questions.map(question => <div className="data-row" key={question.code}>
        <div><Typography variant="subtitle2">{question.prompt}</Typography>
          <Typography sx={{ whiteSpace: 'pre-wrap' }}>{responseText(result.answers?.[question.code])}</Typography></div>
        {scores.questions && Object.hasOwn(scores.questions, question.code) && <Typography>{responseText(scores.questions[question.code])}</Typography>}
      </div>)}
      {!!result.goals?.length && <Stack spacing={1}>
        <Typography variant="subtitle2">Goals at publication</Typography>
        {result.goals.map(goal => <Typography key={goal.id} variant="body2">
          {goal.objective}{goal.target.description && ` · ${goal.target.description}`} · {goal.progress}% · {display(goal.state)}
        </Typography>)}
      </Stack>}
      {!!result.evidence?.length && <Stack spacing={1}>
        <Typography variant="subtitle2">Evidence used in this result</Typography>
        <EvidenceLinks reviewId={review.id} evidence={result.evidence} />
      </Stack>}
      <Stack direction="row" flexWrap="wrap" gap={1}>
        <ExportFormat value={format} change={setFormat} />
        <Button disabled={change.isPending} onClick={() => change.mutate(async () => {
          const file = await write<StoredReviewFile>(`/reviews/${review.id}/publications/${submission.id}/exports`, 'POST', { format });
          await downloadFile(file.id, file.filename);
        })}>Download review</Button>
        {employee && latest && !acknowledged &&
          <Button disabled={acknowledgment.isPending} onClick={() => acknowledgment.mutate(() => write(`/reviews/${review.id}/acknowledgments`, 'POST', { publication_id: submission.id }))}>
            Acknowledge revision {submission.revision}
          </Button>}
      </Stack>
    </Panel>
  </section>;
}

type GoalHistory = { version: number; progress?: number; state?: string; note?: string; recorded_at?: string };
type Goal = ReviewGoalSnapshot & { history: GoalHistory[] };

function GoalEditor({ goal, reviewId, editable }: { goal: Goal; reviewId: string; editable: boolean }) {
  const [progress, setProgress] = useState(goal.progress);
  const [state, setState] = useState(goal.state);
  const [note, setNote] = useState('');
  const change = useChange();
  return <Stack spacing={1}>
    <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center">
      <Typography variant="subtitle2">{goal.objective}</Typography>
      <Status value={goal.state} />
      <Typography variant="body2">{goal.progress}%</Typography>
    </Stack>
    <Typography variant="body2">{goal.target.description}{goal.due_date && ` · Due ${goal.due_date}`}</Typography>
    {editable && <Stack component="form" direction="row" gap={1} flexWrap="wrap" onSubmit={event => {
      event.preventDefault();
      change.mutate(async () => {
        await write(`/reviews/${reviewId}/goals/${goal.id}`, 'PATCH', { version: goal.version, progress, state, note: note.trim() || undefined });
        setNote('');
      });
    }}>
      <TextField type="number" label="Progress (%)" value={progress} required onChange={event => setProgress(Number(event.target.value))}
        slotProps={{ htmlInput: { min: 0, max: 100 } }} sx={{ width: 145 }} />
      <TextField select label="Goal status" value={state} onChange={event => setState(event.target.value as Goal['state'])} sx={{ minWidth: 130 }}>
        {(['active', 'completed', 'cancelled'] as const).map(value => <MenuItem key={value} value={value}>{display(value)}</MenuItem>)}
      </TextField>
      <TextField label="Progress note" value={note} onChange={event => setNote(event.target.value)} />
      <Button type="submit" disabled={change.isPending}>Update progress</Button>
    </Stack>}
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {!!goal.history?.length && <details>
      <summary>Progress history</summary>
      <ul>{goal.history.map(item => <li key={item.version}>
        {item.recorded_at ? `${new Date(item.recorded_at).toLocaleString()} · ` : ''}{item.progress != null ? `${item.progress}% · ` : ''}
        {item.state && display(item.state)}{item.note && ` · ${item.note}`}
      </li>)}</ul>
    </details>}
  </Stack>;
}

export function ReviewGoals({ reviewId, editable }: { reviewId: string; editable: boolean }) {
  const [objective, setObjective] = useState('');
  const [target, setTarget] = useState('');
  const [due, setDue] = useState('');
  const path = `/reviews/${reviewId}/goals`;
  const goals = useRecord<Goal[]>(path);
  const change = useChange();
  return <Panel title="Review goals">
    <Feedback error={goals.error} loading={goals.isPending}>
      {goals.data?.length ? goals.data.map(goal => <GoalEditor key={`${goal.id}:${goal.version}`} goal={goal} reviewId={reviewId} editable={editable} />) :
        <Typography variant="body2" color="text.secondary">No goals have been recorded for this review.</Typography>}
    </Feedback>
    {editable && <Stack component="form" direction="row" gap={1} flexWrap="wrap" onSubmit={event => {
      event.preventDefault();
      change.mutate(async () => {
        await write(path, 'POST', { objective: objective.trim(), target: target.trim(), due_date: due || undefined });
        setObjective(''); setTarget(''); setDue('');
      });
    }}>
      <TextField label="Objective" value={objective} onChange={event => setObjective(event.target.value)} required />
      <TextField label="Target" value={target} onChange={event => setTarget(event.target.value)} required />
      <TextField type="date" label="Goal due date" value={due} onChange={event => setDue(event.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
      <Button type="submit" disabled={change.isPending || !objective.trim() || !target.trim()}>Add goal</Button>
    </Stack>}
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
  </Panel>;
}
