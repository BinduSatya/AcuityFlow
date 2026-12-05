import { Alert, Button, MenuItem, Stack, TextField, Typography } from '@mui/material';
import AssignmentTurnedInOutlinedIcon from '@mui/icons-material/AssignmentTurnedInOutlined';
import EventBusyOutlinedIcon from '@mui/icons-material/EventBusyOutlined';
import FlagOutlinedIcon from '@mui/icons-material/FlagOutlined';
import GroupsOutlinedIcon from '@mui/icons-material/GroupsOutlined';
import HourglassTopOutlinedIcon from '@mui/icons-material/HourglassTopOutlined';
import InsightsOutlinedIcon from '@mui/icons-material/InsightsOutlined';
import TaskAltOutlinedIcon from '@mui/icons-material/TaskAltOutlined';
import { useState } from 'react';
import { write } from '../api/client';
import { type Actor, businessDate, display, EmptyState, Feedback, Panel, Segmented, StatCard, Status, tone, type Tone, useChange, useList, useRecord } from './native';
import { GoalEditor, stageLabels } from './ReviewOperations';
import type { EmployeeGoal, GoalOwner, ReviewSummary, TeamReview } from './reviewTypes';

export type ReviewTab = 'tasks' | 'mine' | 'feedback' | 'team' | 'goals' | 'overview' | 'manage' | 'setup';
type Progress = Pick<ReviewSummary, 'id' | 'stage' | 'overdue'> & { missing_reviewer?: boolean };

export const stageOrder = ['self', 'feedback', 'formal', 'acknowledgment', 'completed'] as const;
const stageTone: Record<string, Tone> = { self: 'sky', feedback: 'violet', formal: 'amber', acknowledgment: 'cyan', completed: 'emerald' };
const DAY = 86_400_000;

function when(value?: string) {
  return value ? new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '';
}

function dueSoon(value?: string) {
  if (!value) return false;
  const left = new Date(value).getTime() - Date.now();
  return left > 0 && left <= 2 * DAY;
}

function countStages(reviews: Progress[]) {
  const counts: Record<string, number> = {};
  for (const review of reviews) counts[review.stage] = (counts[review.stage] ?? 0) + 1;
  return counts;
}

/** Proportional bar of review stages with a legend (spec 15.24). */
export function StageBar({ reviews }: { reviews: Progress[] }) {
  const counts = countStages(reviews);
  if (!reviews.length) return null;
  return <Stack spacing={1}>
    <div className="stage-bar" role="img" aria-label={stageOrder.map(stage => `${stageLabels[stage]} ${counts[stage] ?? 0}`).join(', ')}>
      {stageOrder.map(stage => counts[stage] ? <span key={stage} style={{ ...tone(stageTone[stage]), flex: counts[stage] }} /> : null)}
    </div>
    <div className="stage-legend">
      {stageOrder.map(stage => <span key={stage} style={tone(stageTone[stage])}><i />{stageLabels[stage]} · {counts[stage] ?? 0}</span>)}
    </div>
  </Stack>;
}

// ---------------------------------------------------------------------------------------------
// My tasks (spec 13.09): what the signed-in user must do next, across every role they hold.
// ---------------------------------------------------------------------------------------------

type ReviewTask = { review: ReviewSummary; tab: ReviewTab; title: string; detail: string; due?: string; overdue: boolean };

export function reviewTasks(actor: Actor, reviews: ReviewSummary[]): ReviewTask[] {
  const tasks: ReviewTask[] = [];
  for (const review of reviews) {
    const name = review.employee_name || 'Employee';
    if (review.employee_id === actor.userId) {
      if (review.stage === 'self') tasks.push({ review, tab: 'mine', title: 'Complete your self-review', detail: review.name, due: review.self_deadline, overdue: review.overdue });
      if (review.stage === 'acknowledgment') tasks.push({ review, tab: 'mine', title: 'Read and acknowledge your published review', detail: review.name, overdue: false });
    } else if (review.is_review_admin) {
      if (review.stage === 'formal') tasks.push({ review, tab: 'manage', title: `Complete the formal review for ${name}`, detail: review.name, due: review.formal_deadline, overdue: review.overdue });
      else if (review.overdue && (review.stage === 'self' || review.stage === 'feedback')) {
        tasks.push({ review, tab: 'manage', title: `Follow up on overdue ${stageLabels[review.stage].toLowerCase()} for ${name}`, detail: review.name,
          due: review.stage === 'self' ? review.self_deadline : review.feedback_deadline, overdue: true });
      }
    } else if (review.stage === 'feedback') {
      tasks.push({ review, tab: 'feedback', title: `Give manager feedback for ${name}`, detail: review.name, due: review.feedback_deadline, overdue: review.overdue });
    }
  }
  return tasks.sort((a, b) => Number(b.overdue) - Number(a.overdue) || (a.due ? Date.parse(a.due) : Infinity) - (b.due ? Date.parse(b.due) : Infinity));
}

export function ReviewTasks({ actor, reviews, open }: { actor: Actor; reviews: ReviewSummary[]; open: (id: string, tab: ReviewTab) => void }) {
  const tasks = reviewTasks(actor, reviews);
  const mine = reviews.filter(review => review.employee_id === actor.userId);
  const overdue = tasks.filter(task => task.overdue).length;
  const soon = tasks.filter(task => !task.overdue && dueSoon(task.due)).length;
  return <Stack spacing={2}>
    <div className="metric-grid">
      <StatCard label="Open tasks" value={tasks.length} detail="Waiting for you" icon={AssignmentTurnedInOutlinedIcon} color="indigo" />
      <StatCard label="Overdue" value={overdue} detail="Past their deadline" icon={EventBusyOutlinedIcon} color="rose" />
      <StatCard label="Due in 48 hours" value={soon} detail="Coming up soon" icon={HourglassTopOutlinedIcon} color="amber" />
      <StatCard label="My reviews" value={mine.length} detail={`${mine.filter(review => review.stage === 'completed').length} completed`} icon={TaskAltOutlinedIcon} color="emerald"
        onClick={mine.length ? () => open(mine[0].id, 'mine') : undefined} />
    </div>
    <Panel title="My review tasks" subtitle="Self-reviews, feedback requests, formal reviews and acknowledgments assigned to you" icon={AssignmentTurnedInOutlinedIcon} badge={tasks.length}>
      {tasks.length ? <div className="list">{tasks.map(task => <div className="list-row" key={`${task.review.id}:${task.title}`}>
        <div className="grow">
          <div className="title wrap">{task.title}</div>
          <div className="sub">{task.detail}{task.due && ` · due ${when(task.due)}`}</div>
        </div>
        <div className="end">
          {task.overdue ? <Status value="overdue" /> : dueSoon(task.due) && <Status value="due_soon" />}
          <Button size="small" variant="outlined" onClick={() => open(task.review.id, task.tab)}>Open</Button>
        </div>
      </div>)}</div> : <EmptyState title="You're all caught up" icon={TaskAltOutlinedIcon}>No review tasks need your attention right now.</EmptyState>}
    </Panel>
  </Stack>;
}

// ---------------------------------------------------------------------------------------------
// Manager team progress (spec 15.24, private by 15.22: stages only, no review content).
// ---------------------------------------------------------------------------------------------

function nextDeadline(review: TeamReview) {
  if (review.stage === 'self') return review.self_deadline;
  if (review.stage === 'feedback') return review.feedback_deadline;
  if (review.stage === 'formal') return review.formal_deadline;
  return undefined;
}

export function TeamProgress({ open }: { open: (id: string, tab: ReviewTab) => void }) {
  const team = useList<TeamReview>('/review-team-progress');
  const [cycle, setCycle] = useState('');
  const records = team.data || [];
  const cycles = Array.from(new Map(records.map(row => [row.cycle_id, row.name])));
  const shown = records.filter(row => !cycle || row.cycle_id === cycle);
  const people = new Set(shown.map(row => row.employee_id)).size;
  return <Feedback error={team.error} loading={team.isPending}>
    <Stack spacing={2}>
      <Alert severity="info" icon={false}>You can see review stages and deadlines for the people you manage. Self-reviews, scores and published results stay private to the employee and the Admin.</Alert>
      <div className="metric-grid">
        <StatCard label="People" value={people} detail={`${shown.length} reviews`} icon={GroupsOutlinedIcon} color="indigo" />
        <StatCard label="Self-review pending" value={shown.filter(row => row.stage === 'self').length} detail="Not yet submitted" icon={HourglassTopOutlinedIcon} color="sky" />
        <StatCard label="Your feedback pending" value={shown.reduce((sum, row) => sum + row.my_feedback_pending, 0)} detail="Assigned to you" icon={AssignmentTurnedInOutlinedIcon} color="violet" />
        <StatCard label="Overdue" value={shown.filter(row => row.overdue).length} detail="Past a stage deadline" icon={EventBusyOutlinedIcon} color="rose" />
        <StatCard label="Completed" value={shown.filter(row => row.stage === 'completed').length} detail="Published and acknowledged" icon={TaskAltOutlinedIcon} color="emerald" />
      </div>
      <Panel title="Team review progress" icon={InsightsOutlinedIcon} badge={shown.length}
        action={cycles.length > 1 ? <TextField select size="small" label="Review cycle" value={cycle} onChange={event => setCycle(event.target.value)} sx={{ minWidth: 190 }}>
          <MenuItem value="">All cycles</MenuItem>{cycles.map(([id, name]) => <MenuItem key={id} value={id}>{name}</MenuItem>)}
        </TextField> : undefined}>
        <StageBar reviews={shown} />
        {shown.length ? <div className="list">{shown.map(row => {
          const deadline = nextDeadline(row);
          return <div className="list-row" key={row.id}>
            <div className="grow">
              <div className="title">{row.employee_name}</div>
              <div className="sub">{row.name} · {row.period_start} to {row.period_end}{deadline && ` · ${stageLabels[row.stage]} due ${when(deadline)}`}</div>
              {row.feedback_total > 0 && <div className="sub">Manager feedback · {row.feedback_total - row.feedback_pending} of {row.feedback_total} submitted</div>}
            </div>
            <div className="end">
              <Status value={row.stage} />
              {row.overdue && <Status value="overdue" />}
              {row.missing_reviewer && <Status value="missing_reviewer" />}
              {row.my_feedback_pending > 0 && <Button size="small" variant="outlined" onClick={() => open(row.id, 'feedback')}>Give feedback</Button>}
            </div>
          </div>;
        })}</div> : <EmptyState title="No team reviews">Reviews for people you manage will appear here once an Admin starts a cycle.</EmptyState>}
      </Panel>
    </Stack>
  </Feedback>;
}

// ---------------------------------------------------------------------------------------------
// Admin cycle overview (spec 15.24): progress of every cycle the Admin owns.
// ---------------------------------------------------------------------------------------------

export function CycleOverview({ reviews, openCycle, open }: {
  reviews: ReviewSummary[]; openCycle: (cycle: string) => void; open: (id: string, tab: ReviewTab) => void;
}) {
  const owned = reviews.filter(review => review.is_review_admin);
  const grouped = new Map<string, ReviewSummary[]>();
  for (const review of owned) grouped.set(review.cycle_id, [...(grouped.get(review.cycle_id) ?? []), review]);
  const cycles = Array.from(grouped.values());
  const overdue = owned.filter(review => review.overdue);
  return <Stack spacing={2}>
    <div className="metric-grid">
      <StatCard label="Review cycles" value={cycles.length} detail={`${owned.length} reviews`} icon={InsightsOutlinedIcon} color="indigo" />
      <StatCard label="Awaiting formal review" value={owned.filter(review => review.stage === 'formal').length} detail="Ready for your evaluation" icon={AssignmentTurnedInOutlinedIcon} color="amber" />
      <StatCard label="Overdue" value={overdue.length} detail="Past a stage deadline" icon={EventBusyOutlinedIcon} color="rose" />
      <StatCard label="Missing reviewer" value={owned.filter(review => review.missing_reviewer).length} detail="No manager feedback assigned" icon={GroupsOutlinedIcon} color="slate" />
      <StatCard label="Completed" value={owned.filter(review => review.stage === 'completed').length} detail="Published and acknowledged" icon={TaskAltOutlinedIcon} color="emerald" />
    </div>
    <Panel title="Cycle progress" subtitle="Stage of every review across self-review, feedback, formal review, publication and acknowledgment" icon={InsightsOutlinedIcon} badge={cycles.length}>
      {cycles.length ? <div className="list">{cycles.map(rows => {
        const first = rows[0];
        const late = rows.filter(review => review.overdue).length;
        return <div className="list-row align-top" key={first.cycle_id}>
          <Stack spacing={1} className="grow">
            <div>
              <div className="title wrap">{first.name}</div>
              <div className="sub">{display(first.kind)} · {first.period_start} to {first.period_end} · {rows.length} reviews{late > 0 && ` · ${late} overdue`}</div>
            </div>
            <StageBar reviews={rows} />
          </Stack>
          <div className="end"><Button size="small" variant="outlined" onClick={() => openCycle(first.cycle_id)}>View reviews</Button></div>
        </div>;
      })}</div> : <EmptyState title="No review cycles yet">Start a cycle from Templates & cycles.</EmptyState>}
    </Panel>
    {overdue.length > 0 && <Panel title="Overdue reviews" icon={EventBusyOutlinedIcon} badge={overdue.length} collapsible>
      <div className="list">{overdue.map(review => <div className="list-row" key={review.id}>
        <div className="grow"><div className="title">{review.employee_name || 'Employee'}</div><div className="sub">{review.name} · {stageLabels[review.stage] || display(review.stage)}</div></div>
        <div className="end"><Status value="overdue" /><Button size="small" onClick={() => open(review.id, 'manage')}>Open</Button></div>
      </div>)}</div>
    </Panel>}
  </Stack>;
}

// ---------------------------------------------------------------------------------------------
// Goals (spec 16.x, 13.10): own goals, and team goals for managers and Admins.
// ---------------------------------------------------------------------------------------------

function GoalForm({ owners, actor }: { owners: GoalOwner[]; actor: Actor }) {
  const [employee, setEmployee] = useState(actor.userId);
  const [cycle, setCycle] = useState('');
  const [objective, setObjective] = useState('');
  const [target, setTarget] = useState('');
  const [due, setDue] = useState('');
  const change = useChange();
  const owner = owners.find(person => person.user_id === employee);
  return <details className="disclosure"><summary>Add a goal</summary><div style={{ padding: '4px 16px 16px' }}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {change.isSuccess && <Alert severity="success">Goal added.</Alert>}
    <Stack component="form" spacing={2} onSubmit={event => {
      event.preventDefault();
      change.mutate(async () => {
        await write('/goals', 'POST', { employee_id: employee, cycle_id: cycle || undefined, objective: objective.trim(), target: target.trim(), due_date: due || undefined });
        setObjective(''); setTarget(''); setDue(''); setCycle('');
      });
    }}>
      <Stack direction={{ xs: 'column', md: 'row' }} gap={2}>
        {owners.length > 1 && <TextField select label="Goal owner" value={employee} onChange={event => { setEmployee(event.target.value); setCycle(''); }} sx={{ minWidth: 200 }}>
          {owners.map(person => <MenuItem key={person.user_id} value={person.user_id}>{person.user_id === actor.userId ? `${person.name} (me)` : person.name}</MenuItem>)}
        </TextField>}
        <TextField select label="Review cycle" value={cycle} onChange={event => setCycle(event.target.value)} sx={{ minWidth: 220 }}
          helperText="Optional. Evaluators see linked goals in that review.">
          <MenuItem value="">Not linked</MenuItem>
          {owner?.cycles.map(item => <MenuItem key={item.cycle_id} value={item.cycle_id}>{item.name}</MenuItem>)}
        </TextField>
        <TextField type="date" label="Target date" value={due} onChange={event => setDue(event.target.value)} slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: businessDate() } }} />
      </Stack>
      <TextField label="Objective" value={objective} onChange={event => setObjective(event.target.value)} required fullWidth />
      <TextField label="Target and success criteria" value={target} onChange={event => setTarget(event.target.value)} required fullWidth multiline />
      <Button type="submit" variant="contained" sx={{ alignSelf: 'flex-start' }} disabled={change.isPending || !objective.trim() || !target.trim()}>Add goal</Button>
    </Stack>
  </div></details>;
}

function GoalCard({ goal, team }: { goal: EmployeeGoal; team: boolean }) {
  const late = goal.state === 'active' && !!goal.due_date && goal.due_date < businessDate();
  return <div className="list-row align-top">
    <Stack spacing={1} className="grow">
      <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center">
        {team && <Typography variant="caption" color="text.secondary">{goal.employee_name}</Typography>}
        {goal.cycle_name && <Status value="linked" />}
        {goal.cycle_name && <Typography variant="caption" color="text.secondary">{goal.cycle_name}</Typography>}
        {late && <Status value="overdue" />}
        {goal.created_by_name && <Typography variant="caption" color="text.secondary">Set by {goal.created_by_name}</Typography>}
      </Stack>
      <GoalEditor goal={goal} path={`/goals/${goal.id}`} editable={goal.state === 'active'} />
    </Stack>
  </div>;
}

export function GoalsBoard({ actor, canSeeTeam }: { actor: Actor; canSeeTeam: boolean }) {
  const [scope, setScope] = useState<'mine' | 'team'>('mine');
  const goals = useList<EmployeeGoal>(`/goals?scope=${scope}`);
  const owners = useRecord<GoalOwner[]>('/goal-owners');
  const [state, setState] = useState<'active' | 'completed' | 'cancelled' | 'all'>('active');
  const records = goals.data || [];
  const shown = records.filter(goal => state === 'all' || goal.state === state);
  const today = businessDate();
  const team = scope === 'team';
  return <Stack spacing={2}>
    <div className="metric-grid">
      <StatCard label="Active goals" value={records.filter(goal => goal.state === 'active').length} icon={FlagOutlinedIcon} color="indigo" onClick={() => setState('active')} selected={state === 'active'} />
      <StatCard label="Overdue" value={records.filter(goal => goal.state === 'active' && goal.due_date && goal.due_date < today).length} icon={EventBusyOutlinedIcon} color="rose" />
      <StatCard label="Completed" value={records.filter(goal => goal.state === 'completed').length} icon={TaskAltOutlinedIcon} color="emerald" onClick={() => setState('completed')} selected={state === 'completed'} />
      <StatCard label="Average progress" value={records.length ? `${Math.round(records.filter(goal => goal.state !== 'cancelled').reduce((sum, goal) => sum + Number(goal.progress || 0), 0) / Math.max(1, records.filter(goal => goal.state !== 'cancelled').length))}%` : '—'} icon={InsightsOutlinedIcon} color="cyan" />
    </div>
    <Panel title={team ? 'Team goals' : 'My goals'} subtitle="Objectives with targets, deadlines and a dated progress history" icon={FlagOutlinedIcon} badge={shown.length}
      action={<Stack direction="row" gap={1} flexWrap="wrap">
        {canSeeTeam && <Segmented label="Goal owner" value={scope} onChange={setScope} options={[{ value: 'mine', label: 'Mine' }, { value: 'team', label: 'Team' }]} />}
        <Segmented label="Goal status" value={state} onChange={setState} options={(['active', 'completed', 'cancelled', 'all'] as const).map(value => ({ value, label: display(value) }))} />
      </Stack>}>
      {owners.data && <GoalForm owners={owners.data} actor={actor} />}
      <Feedback error={goals.error} loading={goals.isPending}>
        {shown.length ? <div className="list">{shown.map(goal => <GoalCard key={`${goal.id}:${goal.version}`} goal={goal} team={team} />)}</div>
          : <EmptyState title="No goals" icon={FlagOutlinedIcon}>{team ? 'No goals match this filter for the people you manage.' : 'Add a goal to track an objective and its progress.'}</EmptyState>}
      </Feedback>
    </Panel>
  </Stack>;
}
