import { Alert, Button, Checkbox, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useEffect, useState } from 'react';
import { write } from '../api/client';
import { type Actor, type Unit, type User, businessDate, Feedback, Panel, useChange, useRecord } from './native';
import { defaultScoring, type ReviewQuestion, type ReviewTemplate, type ScoringPolicy, type TemplateApplicability } from './reviewTypes';

const blankQuestion: ReviewQuestion = { code: '', prompt: '', required: true, scored: false, weight: 1, kind: 'text' };
const monthly: ReviewQuestion[] = [
  { ...blankQuestion, code: 'delivery', section: 'Delivery and quality', prompt: 'What did you deliver and what made it challenging?', scored: true, weight: 3 },
  { ...blankQuestion, code: 'peer_reviews', section: 'Delivery and quality', minimum: 0, prompt: 'How many peer reviews did you complete?', kind: 'number', required: false, allow_na: true },
  { ...blankQuestion, code: 'quality', section: 'Delivery and quality', prompt: 'How did you improve quality or prevent defects?', scored: true, weight: 2 },
  { ...blankQuestion, code: 'learning', section: 'Learning and support', prompt: 'What did you learn or introduce?' },
  { ...blankQuestion, code: 'support', section: 'Learning and support', prompt: 'What demos, customer support or internal support did you provide?', required: false, allow_na: true },
  { ...blankQuestion, code: 'reflection', section: 'Reflection and goals', prompt: 'What went well and what would you change?' },
  { ...blankQuestion, code: 'goals', section: 'Reflection and goals', prompt: 'What goals will you work toward next?' },
];
const semiannual: ReviewQuestion[] = [
  { ...blankQuestion, code: 'delivery', prompt: 'What outcomes did you deliver over the review period?', scored: true, weight: 35 },
  { ...blankQuestion, code: 'quality', prompt: 'How did you improve the quality and reliability of your work?', scored: true, weight: 25 },
  { ...blankQuestion, code: 'collaboration', prompt: 'How did you support your team and stakeholders?', scored: true, weight: 20 },
  { ...blankQuestion, code: 'growth', prompt: 'What skills did you develop and apply?', scored: true, weight: 20 },
  { ...blankQuestion, code: 'goals', prompt: 'What goals will you work toward next?' },
];

function QuestionEditor({ question, onChange, onRemove }: {
  question: ReviewQuestion; onChange: (partial: Partial<ReviewQuestion>) => void; onRemove?: () => void;
}) {
  const kind = question.kind ?? 'text';
  return <Stack spacing={1}>
    <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
      <TextField label="Question code" required value={question.code} onChange={event => onChange({ code: event.target.value })} slotProps={{ htmlInput: { pattern: '[A-Za-z0-9_\\-]{1,32}' } }} />
      <TextField label="Prompt" required fullWidth value={question.prompt} onChange={event => onChange({ prompt: event.target.value })} />
      <TextField select label="Answer type" value={kind} onChange={event => {
        const kind = event.target.value as ReviewQuestion['kind'];
        onChange({ kind, minimum: undefined, maximum: undefined });
      }} sx={{ minWidth: 135 }}>
        <MenuItem value="text">Text</MenuItem><MenuItem value="number">Number</MenuItem><MenuItem value="choice">Choice</MenuItem>
      </TextField>
    </Stack>
    <Stack direction="row" spacing={2}>
      <TextField label="Section" value={question.section ?? ''} onChange={event => onChange({ section: event.target.value || undefined })} />
      {kind === 'number' && <>
        <TextField type="number" label="Answer minimum" value={question.minimum ?? ''}
          onChange={event => onChange({ minimum: event.target.value === '' ? undefined : Number(event.target.value) })} slotProps={{ htmlInput: { step: 'any' } }} />
        <TextField type="number" label="Answer maximum" value={question.maximum ?? ''}
          onChange={event => onChange({ maximum: event.target.value === '' ? undefined : Number(event.target.value) })} slotProps={{ htmlInput: { step: 'any' } }} />
      </>}
    </Stack>
    {kind === 'choice' && <TextField label="Choices, one per line" multiline required
      value={question.options?.join('\n') ?? ''} onChange={event => onChange({ options: event.target.value.split('\n') })} />}
    <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center">
      <FormControlLabel label="Required" control={<Checkbox checked={question.required} onChange={event => onChange({ required: event.target.checked })} />} />
      <FormControlLabel label="Allow not applicable" control={<Checkbox checked={question.allow_na ?? false} onChange={event => onChange({ allow_na: event.target.checked })} />} />
      <FormControlLabel label="Scored" control={<Checkbox checked={question.scored} onChange={event => onChange({ scored: event.target.checked })} />} />
      {question.scored && <TextField type="number" size="small" required label="Criterion weight" value={question.weight}
        onChange={event => onChange({ weight: Number(event.target.value) })} slotProps={{ htmlInput: { min: 1, max: 100 } }} sx={{ width: 130 }} />}
      {onRemove && <Button onClick={onRemove}>Remove question</Button>}
    </Stack>
  </Stack>;
}

function ScoreSettings({ scoring, users, change }: { scoring: ScoringPolicy; users: User[]; change: (partial: Partial<ScoringPolicy>) => void }) {
  const weights = scoring.manager_weights ?? {};
  const [manager, setManager] = useState('');
  function reviseBand(index: number, patch: Partial<ScoringPolicy['bands'][number]>) {
    change({ bands: scoring.bands.map((band, position) => position === index ? { ...band, ...patch } : band) });
  }
  return <Stack spacing={1}>
    <Stack direction={{ xs: 'column', md: 'row' }} gap={2}>
      <TextField select label="Scoring policy" value={scoring.mode} onChange={event => change({ mode: event.target.value as ScoringPolicy['mode'], ...(event.target.value === 'admin' && { manager_weights: {} }) })} sx={{ minWidth: 205 }}>
        <MenuItem value="admin">Admin ratings</MenuItem><MenuItem value="manager_average">Consolidated manager ratings</MenuItem>
      </TextField>
      <TextField type="number" label="Minimum score" value={scoring.min} required onChange={event => change({ min: Number(event.target.value) })} slotProps={{ htmlInput: { step: 'any' } }} />
      <TextField type="number" label="Maximum score" value={scoring.max} required onChange={event => change({ max: Number(event.target.value) })} slotProps={{ htmlInput: { step: 'any' } }} />
      <TextField select label="Missing scores" value={scoring.missing} onChange={event => change({ missing: event.target.value as ScoringPolicy['missing'] })} sx={{ minWidth: 170 }}>
        <MenuItem value="exclude">Exclude</MenuItem><MenuItem value="zero">Count as zero</MenuItem><MenuItem value="require">Require a score</MenuItem>
      </TextField>
    </Stack>
    {scoring.bands.map((band, index) => <Stack direction="row" gap={1} key={index}>
      <TextField required label="Rating band" value={band.label} onChange={event => reviseBand(index, { label: event.target.value })} />
      <TextField required type="number" label="Band starts at" value={band.min} onChange={event => reviseBand(index, { min: Number(event.target.value) })}
        slotProps={{ htmlInput: { step: 'any', min: scoring.min, max: scoring.max } }} />
      <Button onClick={() => change({ bands: scoring.bands.filter((_, current) => current !== index) })}>Remove band</Button>
    </Stack>)}
    <Button sx={{ alignSelf: 'flex-start' }} disabled={scoring.bands.length >= 20} onClick={() => change({ bands: [...scoring.bands, { label: '', min: scoring.min }] })}>Add rating band</Button>
    {scoring.mode === 'manager_average' && <>
      {Object.entries(weights).map(([id, weight]) => <Stack key={id} direction="row" gap={1} alignItems="center">
        <Typography>{users.find(user => user.userId === id)?.name || 'Reviewer'}</Typography>
        <TextField label="Reviewer weight" type="number" required value={weight}
          onChange={event => change({ manager_weights: { ...weights, [id]: Number(event.target.value) } })}
          slotProps={{ htmlInput: { min: 0.01, max: 100, step: 'any' } }} sx={{ width: 155 }} />
        <Button onClick={() => change({ manager_weights: Object.fromEntries(Object.entries(weights).filter(([other]) => other !== id)) })}>Remove weight</Button>
      </Stack>)}
      <Stack direction="row" gap={1}>
        <TextField select label="Reviewer with a custom weight" value={manager} onChange={event => setManager(event.target.value)} sx={{ minWidth: 240 }}>
          <MenuItem value="">Select reviewer</MenuItem>
          {users.filter(user => user.status === 'active' && !Object.hasOwn(weights, user.userId)).map(user => <MenuItem key={user.userId} value={user.userId}>{user.name}</MenuItem>)}
        </TextField>
        <Button disabled={!manager} onClick={() => { change({ manager_weights: { ...weights, [manager]: 1 } }); setManager(''); }}>Set weight</Button>
      </Stack>
    </>}
  </Stack>;
}

function UnitSelect({ label, units, value, onChange }: { label: string; units: Unit[]; value: string[]; onChange: (ids: string[]) => void }) {
  return <TextField select label={label} value={value} sx={{ minWidth: 260 }}
    helperText={value.length ? undefined : 'All'}
    slotProps={{ select: { multiple: true, renderValue: selected => (selected as string[]).map(id => units.find(unit => unit.id === id)?.name ?? 'Unknown').join(', ') } }}
    onChange={event => onChange(typeof event.target.value === 'string' ? event.target.value.split(',') : event.target.value as unknown as string[])}>
    {units.map(unit => <MenuItem key={unit.id} value={unit.id}><Checkbox size="small" checked={value.includes(unit.id)} />{unit.name}</MenuItem>)}
  </TextField>;
}

function ApplicabilitySettings({ units, value, change }: { units: Unit[]; value: TemplateApplicability; change: (value: TemplateApplicability) => void }) {
  const departments = units.filter(unit => unit.kind === 'department');
  const designations = units.filter(unit => unit.kind === 'designation');
  return <Stack spacing={1}>
    <Typography variant="subtitle2">Who this template applies to</Typography>
    <Stack direction={{ xs: 'column', md: 'row' }} gap={2}>
      <UnitSelect label="Departments" units={departments} value={value.department_ids ?? []} onChange={ids => change({ ...value, department_ids: ids })} />
      <UnitSelect label="Designations" units={designations} value={value.designation_ids ?? []} onChange={ids => change({ ...value, designation_ids: ids })} />
    </Stack>
    <Typography variant="caption" color="text.secondary">Leave both empty to apply the template to every employee who can complete a self-review. When you start a cycle, matching employees are selected automatically.</Typography>
  </Stack>;
}

const noRules: TemplateApplicability = { department_ids: [], designation_ids: [] };

export function TemplateForm({ templates, users, units = [] }: { templates: ReviewTemplate[]; users: User[]; units?: Unit[] }) {
  const [name, setName] = useState('');
  const [previous, setPrevious] = useState('');
  const [questions, setQuestions] = useState([blankQuestion]);
  const [scoring, setScoring] = useState(defaultScoring);
  const [applicability, setApplicability] = useState<TemplateApplicability>(noRules);
  const change = useChange();

  function loadPreset(kind: 'monthly' | 'semiannual') {
    setPrevious('');
    setName(kind === 'monthly' ? 'Monthly review' : 'Semiannual review');
    setQuestions(kind === 'monthly' ? monthly : semiannual);
    setScoring(kind === 'monthly' ? defaultScoring : {
      ...defaultScoring, bands: [
        { label: 'A (Outstanding)', min: 4.5 }, { label: 'A- (Exceeds)', min: 4 },
        { label: 'B+ (Strong)', min: 3.5 }, { label: 'B (Meets)', min: 3 },
        { label: 'C (Partial)', min: 2.5 }, { label: 'D (Needs Improvement)', min: 2 },
        { label: 'E (Unsatisfactory)', min: 0 },
      ],
    });
  }

  return <Panel title="Review template">
    <Stack direction="row" gap={1} flexWrap="wrap">
      <Button onClick={() => loadPreset('monthly')}>Use monthly preset</Button>
      <Button onClick={() => loadPreset('semiannual')}>Use semiannual preset</Button>
    </Stack>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => {
      event.preventDefault();
      change.mutate(async () => {
        const configured = questions.map(({ options, ...question }) => ({
          ...question, section: question.section?.trim() || undefined, ...(question.kind === 'choice' && { options: options?.map(value => value.trim()).filter(Boolean) }),
        }));
        await write('/review-templates', 'POST', { name: name.trim(), previous_id: previous || null, questions: configured, scoring, applicability });
        setName(''); setPrevious(''); setQuestions([blankQuestion]); setScoring(defaultScoring); setApplicability(noRules);
      });
    }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
        <TextField label="Template name" value={name} onChange={event => setName(event.target.value)} required />
        <TextField select label="Revise template" value={previous} onChange={event => {
          const id = event.target.value;
          const template = templates.find(row => row.id === id);
          setPrevious(id); setName(template?.name || ''); setQuestions(template?.definition.questions || [blankQuestion]);
          setScoring(template?.definition.scoring ?? defaultScoring);
          setApplicability({ ...noRules, ...template?.applicability });
        }} sx={{ minWidth: 230 }}>
          <MenuItem value="">New template</MenuItem>{templates.map(row => <MenuItem key={row.id} value={row.id}>{row.name} · r{row.revision}</MenuItem>)}
        </TextField>
      </Stack>
      <ApplicabilitySettings units={units} value={applicability} change={setApplicability} />
      <ScoreSettings scoring={scoring} users={users} change={partial => setScoring(current => ({ ...current, ...partial }))} />
      {questions.map((question, index) => <QuestionEditor key={index} question={question}
        onChange={partial => setQuestions(rows => rows.map((row, current) => current === index ? { ...row, ...partial } : row))}
        onRemove={questions.length > 1 ? () => setQuestions(rows => rows.filter((_, current) => current !== index)) : undefined} />)}
      <Stack direction="row" flexWrap="wrap" gap={1}>
        <Button disabled={questions.length >= 50} onClick={() => setQuestions(rows => [...rows, blankQuestion])}>Add question</Button>
        <Button type="submit" variant="contained" disabled={change.isPending || !name.trim() || scoring.max <= scoring.min}>Publish template</Button>
      </Stack>
    </Stack>
  </Panel>;
}

const deadlineFields = [
  ['deadline', 'Default deadline'],
  ['self_deadline', 'Self-review deadline'],
  ['feedback_deadline', 'Manager feedback deadline'],
  ['formal_deadline', 'Formal review deadline'],
] as const;

export function CycleForm({ actor, templates, users }: { actor: Actor; templates: ReviewTemplate[]; users: User[] }) {
  const [name, setName] = useState('');
  const [kind, setKind] = useState('monthly');
  const [template, setTemplate] = useState('');
  const [start, setStart] = useState(businessDate());
  const [end, setEnd] = useState(businessDate());
  const [dates, setDates] = useState<Record<string, string>>({ deadline: '' });
  const [selected, setSelected] = useState<string[]>([]);
  const change = useChange();
  const eligibility = useRecord<{ employees: { user_id: string; name: string }[]; rules: Required<TemplateApplicability> }>(
    `/review-templates/${template}/eligible-employees?period_start=${start}&period_end=${end}`, !!template && !!start && !!end && end >= start);
  const eligible = eligibility.data?.employees.map(person => person.user_id);
  const restricted = !!eligibility.data && (eligibility.data.rules.department_ids.length > 0 || eligibility.data.rules.designation_ids.length > 0);
  // Pre-select the employees who match the template's rules for this period (spec 15.03).
  useEffect(() => { if (eligible) setSelected(eligible); }, [eligible?.join(',')]);
  const outside = eligible ? selected.filter(id => !eligible.includes(id)).length : 0;
  return <Panel title="Start a review cycle">
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => {
      event.preventDefault();
      change.mutate(async () => {
        const deadlines = Object.fromEntries(Object.entries(dates).filter(([, value]) => value).map(([key, value]) => [key, new Date(value).toISOString()]));
        await write('/review-cycles', 'POST', { name: name.trim(), kind, template_id: template, period_start: start,
          period_end: end, ...deadlines, employee_ids: selected });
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
      </Stack>
      <Stack direction="row" gap={2} flexWrap="wrap">
        {deadlineFields.map(([key, label]) => <TextField key={key} type="datetime-local" label={label} value={dates[key] ?? ''}
          onChange={event => setDates(current => ({ ...current, [key]: event.target.value }))} required={key === 'deadline'}
          slotProps={{ inputLabel: { shrink: true } }} />)}
      </Stack>
      <Typography variant="subtitle2">Employees to review</Typography>
      {!!template && <Feedback error={eligibility.error} loading={eligibility.isPending}>
        {eligible && <Alert severity="info" action={<Button size="small" onClick={() => setSelected(eligible)}>Select eligible ({eligible.length})</Button>}>
          {restricted ? `${eligible.length} employees match this template's department and designation rules for the period.`
            : `This template applies to everyone. ${eligible.length} employees are eligible for the period.`}
          {outside > 0 && ` ${outside} selected employee${outside === 1 ? ' is' : 's are'} outside the template's rules; this is recorded with the cycle.`}
        </Alert>}
      </Feedback>}
      <Stack direction="row" flexWrap="wrap" gap={1}>{users.filter(user => user.status === 'active' && user.userId !== actor.userId).map(user =>
        <FormControlLabel key={user.userId} label={eligible && !eligible.includes(user.userId) ? `${user.name} (not eligible)` : user.name} control={<Checkbox checked={selected.includes(user.userId)}
          onChange={event => setSelected(previous => event.target.checked ? [...previous, user.userId] : previous.filter(id => id !== user.userId))} />} />)}</Stack>
      <Button type="submit" variant="contained" disabled={change.isPending || !template || !selected.length || !name.trim() || end < start} sx={{ alignSelf: 'flex-start' }}>Start cycle</Button>
    </Stack>
  </Panel>;
}
