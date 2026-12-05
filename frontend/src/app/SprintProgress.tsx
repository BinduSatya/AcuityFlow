import { Alert, Button, Chip, LinearProgress, Stack, Tab, Tabs, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { write } from '../api/client';
import { Feedback, Panel, display, useChange, useRecord } from './native';

type Flag = 'blocked' | 'delayed' | 'over_estimate' | 'stale';
type ProgressTicket = {
  item_id: string; title: string; status: string; sheet_status: string; category: string; owners: string[];
  github_issue_number: number | null; github_repository: string | null; last_update: string | null;
  estimated_minutes?: number; burned_minutes?: number; remaining_minutes?: number | null;
  progress_percent?: number | null; flags?: Flag[]; mine?: boolean;
};
type Member = {
  id: string; name: string; ticket_count: number; completed_count: number; open_count: number; blocked_count: number;
  stale_count: number; attention_count: number; estimated_minutes: number; burned_minutes: number; project?: string;
};
type Block = {
  project_id: string; project_name: string; sprint_id: string; sprint_name: string; start_date: string; end_date: string;
  business_date: string; scope: 'project' | 'own'; consolidated: ProgressTicket[]; tickets: ProgressTicket[];
  members: Member[]; attention: ProgressTicket[];
  burndown: { available_minutes: number; estimated_minutes: number; burned_minutes: number; ideal_remaining_minutes: number | null; actual_remaining_minutes: number };
};
type Answer = { answer: string; tickets?: ProgressTicket[]; members?: Member[] };
type Summary = { project_id: string; sprint_id: string; scope: string; text: string };

const FLAGS: Record<Flag, string> = { blocked: 'Blocked', delayed: 'Delayed', over_estimate: 'Over estimate', stale: 'No update in 2 days' };
const hours = (minutes?: number | null) => minutes == null ? '—' : `${Math.round(minutes / 6) / 10} h`;
const when = (value: string | null) => value ? new Date(value).toLocaleString() : '—';

function Grid({ columns, rows }: { columns: string[]; rows: React.ReactNode[][] }) {
  return <div className="table-scroll"><table className="workspace-table sprint-sheet">
    <thead><tr>{columns.map(c => <th key={c} scope="col">{c}</th>)}</tr></thead>
    <tbody>{rows.length ? rows.map((row, i) => <tr key={i}>{row.map((cell, j) => <td key={j}>{cell}</td>)}</tr>) : <tr><td colSpan={columns.length}>Nothing to show.</td></tr>}</tbody>
  </table></div>;
}

const ticketLink = (t: ProgressTicket) => <Stack gap={0.25}>
  <Link to={`/work-items/${t.item_id}`}>{t.title}</Link>
  {t.github_issue_number && t.github_repository && <a href={`https://github.com/${t.github_repository}/issues/${t.github_issue_number}`}>#{t.github_issue_number}</a>}
</Stack>;
const flags = (t: ProgressTicket) => t.flags?.length
  ? <Stack direction="row" gap={0.5} flexWrap="wrap">{t.flags.map(f => <Chip key={f} size="small" label={FLAGS[f]} color={f === 'blocked' ? 'error' : 'warning'} variant="outlined" />)}</Stack>
  : '—';
const progressBar = (t: ProgressTicket) => t.progress_percent == null ? '—' : <Stack gap={0.5} sx={{ minWidth: 120 }}>
  <LinearProgress variant="determinate" value={Math.min(100, t.progress_percent)} color={t.progress_percent > 100 ? 'warning' : 'primary'} aria-label={`${t.progress_percent}% of estimate burned`} />
  <Typography variant="caption">{hours(t.burned_minutes)} of {hours(t.estimated_minutes)} ({t.progress_percent}%)</Typography>
</Stack>;

function MemberGrid({ members, project }: { members: Member[]; project?: boolean }) {
  return <Grid columns={[...(project ? ['Project'] : []), 'Team member', 'Tickets', 'Done', 'Open', 'Blocked', 'No recent update', 'Need attention', 'Estimated', 'Burned']}
    rows={members.map(m => [...(project ? [m.project] : []), m.name, m.ticket_count, m.completed_count, m.open_count, m.blocked_count, m.stale_count, m.attention_count, hours(m.estimated_minutes), hours(m.burned_minutes)])} />;
}

function SprintBlock({ block }: { block: Block }) {
  const [tab, setTab] = useState(0);
  const burn = block.burndown;
  const done = block.tickets.filter(t => t.status === 'done').length;
  const behind = burn.ideal_remaining_minutes != null && burn.actual_remaining_minutes > burn.ideal_remaining_minutes;
  const tabs = ['Consolidated tickets', 'Team members', 'Ticket progress', `Needs attention (${block.attention.length})`];
  return <details open>
    <summary><strong>{block.project_name}</strong> · {block.sprint_name} · {block.start_date} to {block.end_date}{block.scope === 'own' && ' · showing your work'}</summary>
    <Stack gap={1.5} sx={{ mt: 1.5 }}>
      <Typography variant="body2">
        {done} of {block.tickets.length} {block.scope === 'own' ? 'of your ' : ''}tickets done · {hours(burn.burned_minutes)} burned of {hours(burn.estimated_minutes)} estimated · {hours(burn.available_minutes)} available ·
        {burn.ideal_remaining_minutes != null && <> ideal remaining today {hours(burn.ideal_remaining_minutes)}, actual {hours(burn.actual_remaining_minutes)}{' '}
          <Chip size="small" variant="outlined" color={behind ? 'warning' : 'success'} label={behind ? 'Behind plan' : 'On or ahead of plan'} /></>}
      </Typography>
      <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" aria-label={`${block.project_name} sprint views`}>{tabs.map(t => <Tab key={t} label={t} />)}</Tabs>
      {tab === 0 && <Grid columns={['Ticket', 'Category', 'Status', 'Owners', 'Last updated']} rows={block.consolidated.map(t => [
        <Stack direction="row" gap={1} alignItems="center">{ticketLink(t)}{block.scope === 'own' && t.mine && <Chip size="small" label="Mine" />}</Stack>,
        t.category, t.sheet_status, t.owners.join(', ') || 'Unassigned', when(t.last_update),
      ])} />}
      {tab === 1 && <MemberGrid members={block.members} />}
      {tab === 2 && <Grid columns={['Ticket', 'Status', 'Owners', 'Progress (burned of estimate)', 'Remaining', 'Last updated', 'Flags']} rows={block.tickets.map(t => [
        ticketLink(t), display(t.status), t.owners.join(', ') || 'Unassigned', progressBar(t), hours(t.remaining_minutes), when(t.last_update), flags(t),
      ])} />}
      {tab === 3 && <Grid columns={['Ticket', 'Flags', 'Owners', 'Burned / estimate', 'Last updated']} rows={block.attention.map(t => [
        ticketLink(t), flags(t), t.owners.join(', '), `${hours(t.burned_minutes)} / ${hours(t.estimated_minutes)}`, when(t.last_update),
      ])} />}
    </Stack>
  </details>;
}

function DailySummary() {
  const [show, setShow] = useState(false);
  const summaries = useRecord<Summary[]>('/sprint-progress/summary', show);
  return <Stack gap={1}>
    <Button sx={{ alignSelf: 'flex-start' }} onClick={() => setShow(!show)}>{show ? 'Hide' : 'Preview'} today's sprint summary</Button>
    {show && <Feedback error={summaries.error} loading={summaries.isPending}>
      {summaries.data?.map(s => <pre key={s.sprint_id} style={{ whiteSpace: 'pre-wrap', margin: 0, padding: 12, border: '1px solid var(--af-border)', borderRadius: 8, fontFamily: 'inherit', fontSize: 13 }}>{s.text}</pre>)}
      <Typography variant="body2">Project managers receive this report every working day through Microsoft Teams, or by email when Teams is not configured or fails.</Typography>
    </Feedback>}
  </Stack>;
}

function Ask() {
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState<Answer>();
  const change = useChange();
  const samples = ['Which tickets are blocked or overdue?', 'What has had no update recently?', 'Are we on track with the burndown?', 'How are my tickets doing?', 'Give me the daily summary'];
  const ask = (text: string) => { setQuestion(text); change.mutate(async () => setAnswer(await write<Answer>('/sprint-progress/query', 'POST', { question: text }))); };
  return <Stack gap={1}>
    <Typography variant="subtitle2">Ask about sprint progress</Typography>
    <Stack direction="row" gap={1} flexWrap="wrap">{samples.map(s => <Chip key={s} label={s} onClick={() => ask(s)} variant="outlined" />)}</Stack>
    <Stack component="form" direction={{ xs: 'column', sm: 'row' }} gap={1} onSubmit={e => { e.preventDefault(); ask(question); }}>
      <TextField fullWidth size="small" label="Question" placeholder="How is Renu doing on MS 225?" value={question} onChange={e => setQuestion(e.target.value)} />
      <Button type="submit" variant="contained" disabled={!question.trim() || change.isPending}>Ask</Button>
    </Stack>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {answer && <Stack gap={1}>
      <Typography sx={{ whiteSpace: 'pre-wrap' }}>{answer.answer}</Typography>
      {!!answer.members?.length && <MemberGrid members={answer.members} project />}
      {!!answer.tickets?.length && <Grid columns={['Ticket', 'Status', 'Owners', 'Flags']} rows={answer.tickets.map(t => [ticketLink(t), display(t.status), t.owners.join(', '), flags(t)])} />}
    </Stack>}
  </Stack>;
}

export function ActiveSprintProgress() {
  const records = useRecord<Block[]>('/sprint-progress');
  return <Panel title="Active sprint progress">
    <Feedback error={records.error} loading={records.isPending}>
      {!records.data?.length && <Typography>No active sprints in your scope.</Typography>}
      {records.data?.map(block => <SprintBlock key={block.sprint_id} block={block} />)}
    </Feedback>
    <DailySummary />
    <Ask />
  </Panel>;
}
