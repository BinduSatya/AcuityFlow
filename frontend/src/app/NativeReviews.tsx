import { Alert, Button, Checkbox, FormControlLabel, MenuItem, Stack, Tab, Tabs, TextField, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { can, display, Feedback, Panel, Status, type Actor, type Unit, type User, useList, useRecord } from './native';
import { CycleExport, Publication, PublishForm, ReviewGoals, ReviewWorkflow, stageLabels } from './ReviewOperations';
import { SubmissionForm, SubmissionHistory } from './ReviewResponses';
import { CycleForm, TemplateForm } from './ReviewSetup';
import { CycleOverview, GoalsBoard, type ReviewTab, ReviewTasks, reviewTasks, TeamProgress } from './ReviewWorkspace';
import type { NativeReview, ReviewPublication, ReviewSubmission, ReviewSummary, ReviewTemplate } from './reviewTypes';

function reviewName(summary: ReviewSummary, actor: Actor) {
  return summary.employee_name || (summary.employee_id === actor.userId ? actor.name : 'Employee');
}

function deadlineText(value?: string) {
  return value && new Intl.DateTimeFormat(undefined, { day: '2-digit', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', timeZoneName: 'short' }).format(new Date(value));
}

function reviewStage(stage: string) {
  return stageLabels[stage] || display(stage);
}

function LatestStages({ review }: { review: NativeReview }) {
  const stages = ['self', 'feedback', 'formal', 'acknowledgment', 'completed'];
  const currentIndex = stages.indexOf(review.stage);
  return <Panel title={review.employee_name || review.name}>
    <Typography variant="body2">{review.name} · {review.period_start} to {review.period_end}</Typography>
    <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center">
      <Status value={review.state} />
      {review.stage && <Typography variant="subtitle2">{reviewStage(review.stage)}</Typography>}
      {review.overdue && <Status value="overdue" />}
    </Stack>
    {currentIndex >= 0 && <ol className="review-stage-track" aria-label="Review stages">{stages.map((stage, index) => <li key={stage} className={index < currentIndex ? 'complete' : index === currentIndex ? 'current' : ''} aria-current={index === currentIndex ? 'step' : undefined}>
      <span className="stage-number">{index + 1}</span><span>{stageLabels[stage]}</span>
    </li>)}</ol>}
    <Stack direction="row" gap={2} flexWrap="wrap">
      <Typography variant="body2">Self-review due {deadlineText(review.self_deadline || review.deadline)}</Typography>
      <Typography variant="body2">Feedback due {deadlineText(review.feedback_deadline || review.deadline)}</Typography>
      <Typography variant="body2">Formal review due {deadlineText(review.formal_deadline || review.deadline)}</Typography>
    </Stack>
    {review.self_status && <Typography variant="body2">Self-review · {display(review.self_status)}{review.self_waived_reason && ` · ${review.self_waived_reason}`}</Typography>}
    {review.feedback_total > 0 && <Typography variant="body2">Manager feedback · {review.feedback_pending} outstanding of {review.feedback_total}</Typography>}
    {review.missing_reviewer && !review.feedback_waived && <Alert severity="warning">This review has no assigned manager.</Alert>}
    {review.feedback_waived && <Typography variant="body2">Missing manager feedback was waived.{review.feedback_waived_reason && ` ${review.feedback_waived_reason}`}</Typography>}
  </Panel>;
}

function openUntil(deadline: string) {
  return Date.now() <= new Date(deadline).getTime();
}

function currentSubmission(review: NativeReview, kind: string, states: string[]) {
  return review.submissions.filter(row => row.kind === kind && states.includes(row.state)).at(-1);
}

function submissionTitle(row: ReviewSubmission) {
  const kind = row.kind === 'self' ? 'Self-review' : row.kind === 'formal' ? 'Formal review' : 'Manager feedback';
  const context = row.kind === 'feedback' ? [row.project_name, row.assignee_name].filter(Boolean) : [];
  return [kind, ...context, `revision ${row.revision}`].join(' · ');
}

function ReviewDetails({ review, actor, publicationId }: { review: NativeReview; actor: Actor; publicationId?: string }) {
  const mine = actor.userId === review.employee_id;
  const admin = actor.roles.includes('ADMIN') && !mine && can(actor, 'review.formal') && review.is_review_admin !== false;
  const draft = review.state === 'draft';
  const selfOpen = draft && openUntil(review.self_deadline || review.deadline);
  const feedbackOpen = draft && openUntil(review.feedback_deadline || review.deadline);
  const formalOpen = !draft || openUntil(review.formal_deadline || review.deadline);
  const path = `/reviews/${review.id}`;
  const self = currentSubmission(review, 'self', ['draft', 'submitted']);
  const formalInput = currentSubmission(review, 'formal', ['draft', 'submitted']);
  const formal = currentSubmission(review, 'formal', ['submitted']);
  const publications = review.submissions.filter(row => row.kind === 'publication');
  const latest = publications.at(-1);
  const showPublish = admin && can(actor, 'review.publish') &&
    (!latest || (latest.answers as ReviewPublication).formal_submission_id !== formal?.id);
  const linkedPublication = publicationId ? publications.find(row => row.id === publicationId) : undefined;

  useEffect(() => {
    if (linkedPublication) document.getElementById(`review-publication-${linkedPublication.id}`)?.scrollIntoView({ block: 'start' });
  }, [linkedPublication?.id]);

  return <Stack spacing={2}>
    <LatestStages review={review} />
    {publicationId && !linkedPublication && <Alert severity="warning">The linked publication is unavailable to this account.</Alert>}
    {mine && can(actor, 'review.self') && selfOpen && !['submitted', 'waived'].includes(review.self_status) &&
      <SubmissionForm review={review} title="Self-review" path={`${path}/self`} method="POST" kind="self" previous={self}
        key={self?.id ?? 'self'} />}
    {review.submissions.filter(row => row.kind === 'feedback' && row.state === 'draft' && feedbackOpen && openUntil(row.deadline || review.feedback_deadline || review.deadline) && row.assignee_id === actor.userId && can(actor, 'review.feedback')).map(row =>
      <SubmissionForm key={row.id} review={review}
        title={row.project_name ? `Manager feedback · ${row.project_name}` : 'Manager feedback'}
        path={`${path}/feedback/${row.id}`} method="PUT" kind="feedback" previous={row} />)}
    {admin && formalOpen && <SubmissionForm review={review} title="Formal review" path={`${path}/formal`} method="POST" kind="formal" previous={formalInput}
      key={formalInput?.id ?? 'formal'} />}
    {admin && draft && <ReviewWorkflow review={review} />}
    {showPublish && <PublishForm review={review} formal={formal} hasPublication={!!latest} />}
    {publications.map(row => <Publication key={row.id} review={review} submission={row} employee={mine} highlighted={row.id === linkedPublication?.id} />)}
    <ReviewGoals reviewId={review.id} editable={mine || admin} />
    {review.submissions.filter(row => ['self', 'feedback', 'formal'].includes(row.kind)).map(row => {
      const upload = draft && (
        (row.kind === 'self' && mine && selfOpen) || (row.kind === 'feedback' && row.assignee_id === actor.userId && feedbackOpen && can(actor, 'review.feedback')) ||
        (row.kind === 'formal' && admin)
      ) && !['waived', 'superseded'].includes(row.state);
      return <SubmissionHistory key={row.id} review={review} submission={row} upload={upload} title={submissionTitle(row)} />;
    })}
  </Stack>;
}

function Setup({ actor }: { actor: Actor }) {
  const users = useList<User>('/users', can(actor, 'org.manage'));
  const units = useList<Unit>('/org-units', can(actor, 'org.manage'));
  const templates = useList<ReviewTemplate>('/review-templates');
  return <Feedback error={templates.error || users.error} loading={templates.isPending || (can(actor, 'org.manage') && users.isPending)}>
    <Stack spacing={2}>
      <TemplateForm templates={templates.data || []} users={users.data || []} units={units.data || []} />
      {!!templates.data?.length && !!users.data?.length && <CycleForm actor={actor} templates={templates.data} users={users.data} />}
    </Stack>
  </Feedback>;
}

/** Review list with filters and the selected review's details. URL keeps cycle, review and publication. */
function ReviewBrowser({ actor, records, title, empty, exportable }: {
  actor: Actor; records: ReviewSummary[]; title: string; empty: string; exportable?: boolean;
}) {
  const [search, setSearch] = useSearchParams();
  const [stage, setStage] = useState('');
  const [overdue, setOverdue] = useState(false);
  const cycle = search.get('cycle') || '';
  const requested = search.get('review') || '';
  const publication = search.get('publication') || undefined;
  function update(changes: Record<string, string | undefined>) {
    const next = new URLSearchParams(search);
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value); else next.delete(key);
    }
    setSearch(next);
  }
  const reset = { review: undefined, publication: undefined };
  const cycles = Array.from(new Map(records.map(row => [row.cycle_id, row.name])));
  const filtered = records.filter(row => (!cycle || row.cycle_id === cycle) && (!stage || row.stage === stage) && (!overdue || row.overdue));
  const summary = requested ? records.find(row => row.id === requested) : filtered[0];
  const detail = useRecord<NativeReview>(`/reviews/${encodeURIComponent(summary?.id || requested)}`, !!summary || !!requested);
  const selected = summary && filtered.some(row => row.id === summary.id) ? summary.id : '';
  const overdueCount = filtered.filter(row => row.overdue).length;
  const missingCount = filtered.filter(row => row.missing_reviewer).length;
  const completedCount = filtered.filter(row => row.stage === 'completed').length;

  return <Stack spacing={2}>
    <Panel title={title} badge={filtered.length}>
      <Stack direction="row" gap={2} flexWrap="wrap">
        <TextField select label="Review cycle" size="small" value={cycles.some(([id]) => id === cycle) ? cycle : ''} onChange={event => update({ cycle: event.target.value, ...reset })} sx={{ minWidth: 170 }}>
          <MenuItem value="">All cycles</MenuItem>{cycles.map(([id, name]) => <MenuItem key={id} value={id}>{name}</MenuItem>)}
        </TextField>
        <TextField select label="Review stage" size="small" value={stage} onChange={event => { setStage(event.target.value); update(reset); }} sx={{ minWidth: 175 }}>
          <MenuItem value="">All stages</MenuItem>{Object.entries(stageLabels).map(([id, name]) => <MenuItem key={id} value={id}>{name}</MenuItem>)}
        </TextField>
        <FormControlLabel label="Overdue only" control={<Checkbox checked={overdue} onChange={event => { setOverdue(event.target.checked); update(reset); }} />} />
      </Stack>
      <Typography variant="body2">{filtered.length} reviews · {completedCount} complete · {overdueCount} overdue{missingCount > 0 && ` · ${missingCount} missing a reviewer`}</Typography>
      <Stack spacing={1} sx={{ maxHeight: 320, overflow: 'auto' }}>
        {filtered.map(row => <div className="data-row" key={row.id}>
          <Stack spacing={0.5}>
            <Typography variant="subtitle2">{reviewName(row, actor)}</Typography>
            <Typography variant="body2" color="text.secondary">{row.name}{row.stage && ` · ${reviewStage(row.stage)}`}</Typography>
          </Stack>
          <Stack direction="row" gap={1} alignItems="center">
            {row.overdue && <Status value="overdue" />}
            {row.missing_reviewer && <Status value="missing_reviewer" />}
            <Button aria-current={selected === row.id ? 'true' : undefined}
              aria-label={`Open ${reviewName(row, actor)} review for ${row.name}`}
              variant={selected === row.id ? 'contained' : 'text'} size="small"
              onClick={() => update({ review: row.id, publication: undefined })}>{selected === row.id ? 'Selected' : 'Open'}</Button>
          </Stack>
        </div>)}
      </Stack>
      {!filtered.length && <Alert severity="info">{records.length ? 'No reviews match these filters.' : empty}</Alert>}
      {exportable && cycle && <CycleExport cycle={cycle} reviews={filtered} />}
    </Panel>
    {(summary || requested) && <Feedback error={detail.error} loading={detail.isPending}>
      {detail.data && <ReviewDetails key={detail.data.id} review={detail.data} actor={actor} publicationId={publication} />}
    </Feedback>}
  </Stack>;
}

type TabSpec = { value: ReviewTab; label: string; count?: number };

export default function NativeReviews({ actor }: { actor: Actor }) {
  const admin = actor.roles.includes('ADMIN') && can(actor, 'review.formal');
  const manager = actor.roles.includes('MANAGER');
  const reviews = useList<ReviewSummary>('/reviews');
  const [search, setSearch] = useSearchParams();
  const records = reviews.data || [];
  const mine = records.filter(row => row.employee_id === actor.userId);
  const administered = records.filter(row => row.is_review_admin && row.employee_id !== actor.userId);
  const feedback = records.filter(row => row.employee_id !== actor.userId && !row.is_review_admin);
  const tasks = reviewTasks(actor, records);
  const tabs: TabSpec[] = [
    { value: 'tasks', label: 'My tasks', count: tasks.length },
    ...(can(actor, 'review.self') || mine.length ? [{ value: 'mine' as const, label: 'My reviews' }] : []),
    ...(can(actor, 'review.feedback') && !admin || feedback.length ? [{ value: 'feedback' as const, label: 'Feedback requests', count: feedback.filter(row => row.stage === 'feedback').length }] : []),
    ...(manager ? [{ value: 'team' as const, label: 'Team progress' }] : []),
    { value: 'goals', label: 'Goals' },
    ...(admin ? [
      { value: 'overview' as const, label: 'Cycle overview' },
      { value: 'manage' as const, label: 'All reviews' },
      { value: 'setup' as const, label: 'Templates & cycles' },
    ] : []),
  ];
  const requested = search.get('review');
  // Deep links (for example from email) carry only the review; choose the tab that holds it.
  const linked: ReviewTab | undefined = requested ? (mine.some(row => row.id === requested) ? 'mine'
    : administered.some(row => row.id === requested) ? 'manage'
      : feedback.some(row => row.id === requested) ? 'feedback' : admin ? 'manage' : 'mine') : undefined;
  const asked = search.get('tab') as ReviewTab | null;
  const tab = tabs.find(item => item.value === asked)?.value ?? (linked && tabs.some(item => item.value === linked) ? linked : 'tasks');
  const open = (id: string, target: ReviewTab) => setSearch({ tab: target, review: id });

  return <Stack spacing={2}>
    <div className="review-tabs">
      <Tabs value={tab} onChange={(_, value: ReviewTab) => setSearch({ tab: value })} variant="scrollable" aria-label="Review views">
        {tabs.map(item => <Tab key={item.value} value={item.value} label={item.count ? `${item.label} (${item.count})` : item.label} />)}
      </Tabs>
    </div>
    <Feedback error={reviews.error} loading={reviews.isPending && tab !== 'goals' && tab !== 'setup' && tab !== 'team'}
      variant="reviews" onRetry={() => { void reviews.refetch(); }}>
      {tab === 'tasks' && <ReviewTasks actor={actor} reviews={records} open={open} />}
      {tab === 'mine' && <ReviewBrowser actor={actor} records={mine} title="My reviews"
        empty="You have no reviews yet. They appear here when an Admin starts a review cycle that includes you." />}
      {tab === 'feedback' && <ReviewBrowser actor={actor} records={feedback} title="Feedback requests"
        empty="No manager feedback has been requested from you." />}
      {tab === 'manage' && <ReviewBrowser actor={actor} records={administered} title="All reviews" exportable
        empty="No reviews have been created yet. Start a cycle from Templates & cycles." />}
      {tab === 'overview' && <CycleOverview reviews={records} open={open} openCycle={cycle => setSearch({ tab: 'manage', cycle })} />}
    </Feedback>
    {tab === 'team' && <TeamProgress open={open} />}
    {tab === 'goals' && <GoalsBoard actor={actor} canSeeTeam={manager || admin} />}
    {tab === 'setup' && admin && <Setup actor={actor} />}
  </Stack>;
}
