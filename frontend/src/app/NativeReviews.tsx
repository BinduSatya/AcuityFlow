import { Alert, Button, Checkbox, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { api, downloadFile, write } from '../api/client';
import { type Actor, type User, Avatar, businessDate, can, display, EmptyState, Feedback, Panel, Status, useChange, useList, useRecord } from './native';
import ArticleOutlinedIcon from '@mui/icons-material/ArticleOutlined';
import CampaignOutlinedIcon from '@mui/icons-material/CampaignOutlined';
import EditNoteRoundedIcon from '@mui/icons-material/EditNoteRounded';
import EventRepeatOutlinedIcon from '@mui/icons-material/EventRepeatOutlined';
import FileDownloadOutlinedIcon from '@mui/icons-material/FileDownloadOutlined';
import ForumOutlinedIcon from '@mui/icons-material/ForumOutlined';
import RateReviewOutlinedIcon from '@mui/icons-material/RateReviewOutlined';
import WorkspacePremiumOutlinedIcon from '@mui/icons-material/WorkspacePremiumOutlined';

type Question = { code: string; prompt: string; required: boolean; scored: boolean; weight: number };
type Template = { id: string; name: string; revision: number; definition: { questions: Question[] } };
type ReviewSummary = { id: string; cycle_id: string; name: string; employee_id: string; state: string; version: number; period_start: string; period_end: string; deadline: string };
type Submission = {
  id: string; kind: string; state: string; project_id: string | null; assignee_id: string | null; revision: number; submitted_at: string | null;
  answers: Record<string, string> | { answers: Record<string, string>; rationale: string; formal_submission_id: string };
  scores: Record<string, number> | { weighted_score: number | null; questions: Record<string, number> };
};
type Review = { id: string; employee_id: string; state: string; version: number; deadline: string; definition: Template['definition']; submissions: Submission[] };
type StoredFile = { id: string; filename: string };

const blankQuestion: Question = { code: '', prompt: '', required: true, scored: false, weight: 1 };

function TemplateForm({ templates }: { templates: Template[] }) {
  const [name, setName] = useState('');
  const [previous, setPrevious] = useState('');
  const [questions, setQuestions] = useState([blankQuestion]);
  const change = useChange();
  function revise(index: number, partial: Partial<Question>) {
    setQuestions(rows => rows.map((row, current) => current === index ? { ...row, ...partial } : row));
  }

  return <Panel title="Review templates" subtitle="Create a question set, or revise an existing one" icon={ArticleOutlinedIcon} collapsible defaultOpen={false}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => {
      event.preventDefault();
      change.mutate(async () => {
        await write('/review-templates', 'POST', { name: name.trim(), previous_id: previous || null, questions });
        setName(''); setPrevious(''); setQuestions([blankQuestion]);
      });
    }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField label="Template name" value={name} onChange={event => setName(event.target.value)} required />
        <TextField select label="Revise template" value={previous} onChange={event => {
          const id = event.target.value;
          const template = templates.find(row => row.id === id);
          setPrevious(id); setName(template?.name || ''); setQuestions(template?.definition.questions || [blankQuestion]);
        }} sx={{ minWidth: 230 }}>
          <MenuItem value="">New template</MenuItem>{templates.map(row => <MenuItem key={row.id} value={row.id}>{row.name} · r{row.revision}</MenuItem>)}
        </TextField>
      </Stack>
      {questions.map((question, index) => <Stack key={index} spacing={1} sx={{ p: 2, borderRadius: 3, border: '1px solid var(--af-border)', background: 'var(--af-surface-2)' }}>
        <div className="field-label">Question {index + 1}</div>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
          <TextField label="Question code" required value={question.code} onChange={event => revise(index, { code: event.target.value })} slotProps={{ htmlInput: { pattern: '[A-Za-z0-9_\\-]{1,32}' } }} />
          <TextField label="Prompt" value={question.prompt} onChange={event => revise(index, { prompt: event.target.value })} required fullWidth />
        </Stack>
        <Stack direction="row" gap={1} flexWrap="wrap">
          <FormControlLabel label="Required" control={<Checkbox checked={question.required} onChange={event => revise(index, { required: event.target.checked })} />} />
          <FormControlLabel label="Scored" control={<Checkbox checked={question.scored} onChange={event => revise(index, { scored: event.target.checked })} />} />
          {question.scored && <TextField type="number" size="small" required label="Weight" value={question.weight} onChange={event => revise(index, { weight: Number(event.target.value) })} slotProps={{ htmlInput: { min: 1, max: 100 } }} sx={{ width: 100 }} />}
          {questions.length > 1 && <Button onClick={() => setQuestions(rows => rows.filter((_, current) => current !== index))}>Remove question</Button>}
        </Stack>
      </Stack>)}
      <Stack direction="row" flexWrap="wrap" gap={1}>
        <Button disabled={questions.length >= 50} onClick={() => setQuestions(rows => [...rows, blankQuestion])}>Add question</Button>
        <Button type="submit" variant="contained" disabled={change.isPending || !name.trim()}>Publish template</Button>
      </Stack>
    </Stack>
  </Panel>;
}

function CycleForm({ actor, templates, users }: { actor: Actor; templates: Template[]; users: User[] }) {
  const [name, setName] = useState('');
  const [kind, setKind] = useState('monthly');
  const [template, setTemplate] = useState('');
  const [start, setStart] = useState(businessDate());
  const [end, setEnd] = useState(businessDate());
  const [deadline, setDeadline] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const change = useChange();
  return <Panel title="Start a review cycle" subtitle="Pick a template, a period and the people to review" icon={EventRepeatOutlinedIcon} collapsible defaultOpen={false}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => {
      event.preventDefault();
      change.mutate(async () => {
        await write('/review-cycles', 'POST', { name: name.trim(), kind, template_id: template, period_start: start,
          period_end: end, deadline: new Date(deadline).toISOString(), employee_ids: selected });
        setName(''); setSelected([]);
      });
    }}>
      <Stack direction={{ xs: 'column', lg: 'row' }} spacing={2}>
        <TextField required label="Cycle name" value={name} onChange={event => setName(event.target.value)} />
        <TextField select label="Cycle type" value={kind} onChange={event => setKind(event.target.value)} sx={{ minWidth: 135 }}>
          <MenuItem value="monthly">Monthly</MenuItem><MenuItem value="semiannual">Semiannual</MenuItem>
        </TextField>
        <TextField select required label="Template" value={template} onChange={event => setTemplate(event.target.value)} sx={{ minWidth: 190 }}>
          <MenuItem value="">Select a template</MenuItem>{templates.map(row => <MenuItem key={row.id} value={row.id}>{row.name} · r{row.revision}</MenuItem>)}
        </TextField>
      </Stack>
      <Stack direction={{ xs: 'column', lg: 'row' }} spacing={2}>
        <TextField type="date" label="Period start" value={start} onChange={event => setStart(event.target.value)} required slotProps={{ inputLabel: { shrink: true } }} />
        <TextField type="date" label="Period end" value={end} onChange={event => setEnd(event.target.value)} required slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: start } }} />
        <TextField type="datetime-local" label="Deadline" value={deadline} onChange={event => setDeadline(event.target.value)} required slotProps={{ inputLabel: { shrink: true } }} />
      </Stack>
      <Typography variant="subtitle2">Employees to review</Typography>
      <Stack direction="row" flexWrap="wrap" gap={1}>{users.filter(user => user.status === 'active' && user.userId !== actor.userId).map(user => <FormControlLabel key={user.userId} label={user.name} control={<Checkbox checked={selected.includes(user.userId)} onChange={event => setSelected(previous => event.target.checked ? [...previous, user.userId] : previous.filter(id => id !== user.userId))} />} />)}</Stack>
      <Button type="submit" variant="contained" disabled={change.isPending || !template || !selected.length || !name.trim() || end < start} sx={{ alignSelf: 'flex-start' }}>Start cycle</Button>
    </Stack>
  </Panel>;
}

function SubmissionForm({ questions, title, path, method, formal = false, previous }: {
  questions: Question[]; title: string; path: string; method: string; formal?: boolean; previous?: Submission;
}) {
  const [answers, setAnswers] = useState<Record<string, string>>(previous ? previous.answers as Record<string, string> : {});
  const [scores, setScores] = useState<Record<string, number>>(previous ? previous.scores as Record<string, number> : {});
  const change = useChange();
  return <Panel title={title} subtitle={formal ? 'Scores range from 0 to 5' : 'Answer each question; required ones are marked'} icon={EditNoteRoundedIcon}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {change.isSuccess && <Alert severity="success">Response submitted.</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => { event.preventDefault(); change.mutate(() => write(path, method, { answers, scores: formal ? scores : {} })); }}>
      {questions.map(question => <Stack key={question.code} direction={{ xs: 'column', sm: 'row' }} spacing={1}>
        <TextField label={question.prompt} fullWidth multiline required={question.required} value={answers[question.code] || ''} onChange={event => setAnswers(value => ({ ...value, [question.code]: event.target.value }))} />
        {formal && question.scored && <TextField label="Score" type="number" value={scores[question.code] ?? ''} onChange={event => {
          const { value } = event.target;
          setScores(current => {
            const next = { ...current };
            if (value) next[question.code] = Number(value);
            else delete next[question.code];
            return next;
          });
        }} slotProps={{ htmlInput: { min: 0, max: 5 } }} required={question.required} sx={{ minWidth: 100 }} />}
      </Stack>)}
      <Button type="submit" variant="contained" disabled={change.isPending} sx={{ alignSelf: 'flex-start' }}>Submit response</Button>
    </Stack>
  </Panel>;
}

function Files({ review, submission, upload }: { review: Review; submission: Submission; upload: boolean }) {
  const path = `/reviews/${review.id}/submissions/${submission.id}/attachments`;
  const files = useRecord<StoredFile[]>(path);
  const change = useChange();
  return <Stack spacing={1}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {files.error && <Alert severity="error">{files.error.message}</Alert>}
    {files.data?.map(file => <Button key={file.id} startIcon={<FileDownloadOutlinedIcon />} onClick={() => change.mutate(() => downloadFile(file.id, file.filename))} sx={{ alignSelf: 'flex-start' }}>Download {file.filename}</Button>)}
    {upload && <Button component="label" variant="outlined" sx={{ alignSelf: 'flex-start' }} disabled={change.isPending}>Upload PNG or JPEG<input type="file" hidden accept="image/png,image/jpeg" onChange={event => {
      const file = event.target.files?.[0];
      event.target.value = '';
      if (file) change.mutate(() => api(path, { method: 'POST', headers: { 'Content-Type': file.type }, body: file }));
    }} /></Button>}
  </Stack>;
}

function Publication({ review, submission, employee }: { review: Review; submission: Submission; employee: boolean }) {
  const [format, setFormat] = useState('pdf');
  const change = useChange();
  const acknowledgement = useChange();
  const result = submission.answers as { answers: Record<string, string>; rationale: string };
  const scores = submission.scores as { weighted_score: number | null; questions: Record<string, number> };
  return <Panel title={`Published review · revision ${submission.revision}`} icon={WorkspacePremiumOutlinedIcon}
    badge={scores.weighted_score != null ? `${scores.weighted_score.toLocaleString(undefined, { maximumFractionDigits: 2 })} / 5` : undefined}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {acknowledgement.error && <Alert severity="error">{acknowledgement.error.message}</Alert>}
    {acknowledgement.isSuccess && <Alert severity="success">Publication acknowledged.</Alert>}
    {result.rationale && <Typography className="prose" color="text.secondary">{result.rationale}</Typography>}
    {scores.weighted_score != null && <div className="kpis"><div className="kpi"><div className="k">Weighted score</div><div className="v num">{scores.weighted_score.toLocaleString(undefined, { maximumFractionDigits: 2 })}<small>/ 5</small></div></div></div>}
    {review.definition.questions.map(question => <div className="data-row" key={question.code}><div>
      <Typography variant="subtitle2">{question.prompt}</Typography><Typography sx={{ whiteSpace: 'pre-wrap' }}>{result.answers?.[question.code]}</Typography>
    </div>{scores.questions?.[question.code] != null && <span className="pill num">{scores.questions[question.code]} / 5</span>}</div>)}
    <Stack direction="row" flexWrap="wrap" gap={1}>
      <TextField select size="small" label="File type" value={format} onChange={event => setFormat(event.target.value)} sx={{ minWidth: 115 }}>
        <MenuItem value="pdf">PDF</MenuItem><MenuItem value="docx">DOCX</MenuItem><MenuItem value="xlsx">XLSX</MenuItem>
      </TextField>
      <Button disabled={change.isPending} onClick={() => change.mutate(async () => {
        const file = await write<StoredFile>(`/reviews/${review.id}/publications/${submission.id}/exports`, 'POST', { format });
        await downloadFile(file.id, file.filename);
      })}>Download review</Button>
      {employee && submission.revision === Math.max(...review.submissions.filter(row => row.kind === 'publication').map(row => row.revision)) &&
        <Button disabled={acknowledgement.isPending || acknowledgement.isSuccess} onClick={() => acknowledgement.mutate(() => write(`/reviews/${review.id}/acknowledgments`, 'POST'))}>Acknowledge latest publication</Button>}
    </Stack>
  </Panel>;
}

function ReviewDetails({ review, actor }: { review: Review; actor: Actor }) {
  const mine = actor.userId === review.employee_id;
  const admin = actor.roles.includes('ADMIN') && !mine && can(actor, 'review.formal');
  const open = review.state === 'draft' && new Date(review.deadline).getTime() > Date.now();
  const questions = review.definition.questions;
  const path = `/reviews/${review.id}`;
  const self = review.submissions.filter(row => row.kind === 'self').at(-1);
  const formal = review.submissions.filter(row => row.kind === 'formal').at(-1);
  const publication = review.submissions.filter(row => row.kind === 'publication').at(-1);
  const [reason, setReason] = useState('');
  const change = useChange();

  return <Stack spacing={2.5}>
    {!review.submissions.length && !(mine && open) && !admin && <EmptyState icon={ForumOutlinedIcon} title="Nothing submitted yet">Responses appear here as they are submitted.</EmptyState>}
    {mine && can(actor, 'review.self') && open && <SubmissionForm questions={questions} title="Self review" path={`${path}/self`} method="POST" previous={self} />}
    {admin && <SubmissionForm questions={questions} title="Formal review" path={`${path}/formal`} method="POST" previous={formal} formal />}
    {review.submissions.filter(row => ['self', 'feedback', 'formal'].includes(row.kind)).map(row => <Stack spacing={2} key={row.id}>
      {row.kind === 'feedback' && row.state === 'draft' && open && row.assignee_id === actor.userId && can(actor, 'review.feedback') && <SubmissionForm questions={questions} title="Manager feedback" path={`${path}/feedback/${row.id}`} method="PUT" />}
      <Panel title={`${display(row.kind)} review · revision ${row.revision}`} icon={ForumOutlinedIcon} action={<Status value={row.state} />} collapsible defaultOpen={false}>
        {questions.filter(question => typeof (row.answers as Record<string, string>)[question.code] === 'string').map(question =>
          <div className="data-row" key={question.code}><div><Typography variant="subtitle2">{question.prompt}</Typography><Typography sx={{ whiteSpace: 'pre-wrap' }}>{(row.answers as Record<string, string>)[question.code]}</Typography></div></div>)}
        <Files review={review} submission={row} upload={open && (row.kind === 'self' && mine || row.kind === 'formal' && admin || row.kind === 'feedback' && row.assignee_id === actor.userId && actor.roles.includes('MANAGER') && can(actor, 'review.feedback'))} />
      </Panel>
    </Stack>)}
    {admin && can(actor, 'review.publish') && !!formal && (publication?.answers as { formal_submission_id?: string } | undefined)?.formal_submission_id !== formal.id && <Panel title={publication ? 'Publish a correction' : 'Publish review'} subtitle="Share the formal result with the employee" icon={CampaignOutlinedIcon}>
      {change.error && <Alert severity="error">{change.error.message}</Alert>}
      <Stack component="form" spacing={2} onSubmit={event => {
        event.preventDefault();
        change.mutate(async () => { await write(`${path}/publications`, 'POST', { version: review.version, rationale: reason.trim() }); setReason(''); });
      }}>
        <TextField label="Publication rationale" value={reason} onChange={event => setReason(event.target.value)} required />
        <Button type="submit" variant="contained" sx={{ alignSelf: 'flex-start' }} disabled={!reason.trim() || change.isPending}>Publish revision</Button>
      </Stack>
    </Panel>}
    {review.submissions.filter(row => row.kind === 'publication').map(row => <Publication key={row.id} review={review} submission={row} employee={mine} />)}
  </Stack>;
}

export default function NativeReviews({ actor }: { actor: Actor }) {
  const admin = actor.roles.includes('ADMIN') && can(actor, 'review.formal');
  const users = useList<User>('/users', admin && can(actor, 'org.manage'));
  const templates = useList<Template>('/review-templates', admin);
  const reviews = useList<ReviewSummary>('/reviews');
  const [selected, setSelected] = useState('');
  const summary = reviews.data?.find(row => row.id === selected) || reviews.data?.[0];
  const detail = useRecord<Review>(`/reviews/${summary?.id}`, !!summary);
  const nameOf = (id: string) => users.data?.find(user => user.userId === id)?.name || (actor.userId === id ? actor.name : id);
  return <Stack spacing={3}>
    {admin && <Feedback error={templates.error || users.error} loading={templates.isPending}>
      <Stack spacing={2}>
        <TemplateForm templates={templates.data || []} />
        {!!templates.data?.length && !!users.data?.length && <CycleForm actor={actor} templates={templates.data} users={users.data} />}
      </Stack>
    </Feedback>}
    <Feedback error={reviews.error} loading={reviews.isPending}>
      {summary ? <div className="two-col" style={{ gridTemplateColumns: 'minmax(260px,1fr) minmax(0,2.2fr)' }}>
        <Panel title="Reviews" subtitle="Select one to open it" icon={RateReviewOutlinedIcon} badge={reviews.data?.length}>
          <div className="list">{reviews.data?.map(row => <button type="button" key={row.id} className={`list-row${row.id === summary.id ? ' selected' : ''}`} aria-pressed={row.id === summary.id} onClick={() => setSelected(row.id)}>
            <Avatar name={nameOf(row.employee_id)} small />
            <span className="grow"><div className="title">{nameOf(row.employee_id)}</div><div className="sub">{row.name} · due {new Date(row.deadline).toLocaleDateString()}</div></span>
            <Status value={row.state} />
          </button>)}</div>
        </Panel>
        <Stack spacing={2.5}>
          <div className="sprint-hero">
            <Stack direction="row" gap={1} flexWrap="wrap"><Status value={summary.state} /><span className="pill">{summary.period_start} → {summary.period_end}</span><span className="pill">Due {new Date(summary.deadline).toLocaleString()}</span></Stack>
            <h2>{summary.name}</h2>
            <Typography color="text.secondary">Review for {nameOf(summary.employee_id)}</Typography>
          </div>
          <Feedback error={detail.error} loading={detail.isPending}>{detail.data && <ReviewDetails key={detail.data.id} review={detail.data} actor={actor} />}</Feedback>
        </Stack>
      </div> : <EmptyState icon={RateReviewOutlinedIcon} title="No reviews yet">Reviews you take part in will appear here.</EmptyState>}
    </Feedback>
  </Stack>;
}
