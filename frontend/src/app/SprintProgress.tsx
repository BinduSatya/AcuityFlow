import { Alert, Button, Chip, LinearProgress, Stack, Tab, Tabs, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { write } from '../api/client';
import { EmptyState, Feedback, Panel, display, useChange, useRecord } from './native';
import AutoAwesomeOutlinedIcon from '@mui/icons-material/AutoAwesomeOutlined';
import BoltRoundedIcon from '@mui/icons-material/BoltRounded';
import SummarizeOutlinedIcon from '@mui/icons-material/SummarizeOutlined';
import SendRoundedIcon from '@mui/icons-material/SendRounded';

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
  return <Panel collapsible icon={BoltRoundedIcon} title={`${block.project_name} · ${block.sprint_name}`}
    subtitle={`${block.start_date} → ${block.end_date}${block.scope === 'own' ? ' · showing your work' : ''}`}
    action={burn.ideal_remaining_minutes != null ? <Chip size="small" color={behind ? 'warning' : 'success'} variant="outlined" label={behind ? 'Behind plan' : 'On track'} /> : undefined}>
    <Stack gap={2}>
      <div className="kpis">
        <div className="kpi"><div className="k">{block.scope === 'own' ? 'Your tickets done' : 'Tickets done'}</div><div className="v num">{done}<small>/ {block.tickets.length}</small></div></div>
        <div className="kpi"><div className="k">Burned</div><div className="v num">{hours(burn.burned_minutes)}<small>of {hours(burn.estimated_minutes)}</small></div></div>
        <div className="kpi"><div className="k">Available</div><div className="v num">{hours(burn.available_minutes)}</div></div>
        {burn.ideal_remaining_minutes != null && <div className={`kpi${behind ? ' warn' : ''}`}><div className="k">Remaining (actual / ideal)</div><div className="v num">{hours(burn.actual_remaining_minutes)}<small>/ {hours(burn.ideal_remaining_minutes)}</small></div></div>}
      </div>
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
  </Panel>;
}

function DailySummary() {
  const [show, setShow] = useState(false);
  const summaries = useRecord<Summary[]>('/sprint-progress/summary', show);
  return <Panel title="Today's sprint summary" subtitle="The daily report project managers receive" icon={SummarizeOutlinedIcon}
    action={<Button size="small" variant={show ? 'text' : 'outlined'} onClick={() => setShow(!show)}>{show ? 'Hide' : 'Preview'}</Button>}>
    {show && <Feedback error={summaries.error} loading={summaries.isPending}>
      {summaries.data?.map(s => <pre key={s.sprint_id} style={{ whiteSpace: 'pre-wrap', margin: 0, padding: 16, border: '1px solid var(--af-border)', borderRadius: 12, background: 'var(--af-surface-2)', fontFamily: 'inherit', fontSize: 13, lineHeight: 1.6 }}>{s.text}</pre>)}
    </Feedback>}
    <Typography variant="body2" color="text.secondary">Sent every working day through Microsoft Teams, or by email when Teams is not configured or fails.</Typography>
  </Panel>;
}

function Ask() {
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState<Answer>();
  const change = useChange();
  const samples = ['Which tickets are blocked or overdue?', 'What has had no update recently?', 'Are we on track with the burndown?', 'How are my tickets doing?', 'Give me the daily summary'];
  const ask = (text: string) => { setQuestion(text); change.mutate(async () => setAnswer(await write<Answer>('/sprint-progress/query', 'POST', { question: text }))); };
  return <Panel title="Ask about sprint progress" subtitle="Ask in plain language or tap a suggestion" icon={AutoAwesomeOutlinedIcon}>
    <Stack direction="row" gap={1} flexWrap="wrap">{samples.map(s => <Chip key={s} label={s} onClick={() => ask(s)} variant="outlined" color="primary" />)}</Stack>
    <Stack component="form" direction={{ xs: 'column', sm: 'row' }} gap={1} onSubmit={e => { e.preventDefault(); ask(question); }}>
      <TextField fullWidth size="small" label="Question" placeholder="How is Renu doing on MS 225?" value={question} onChange={e => setQuestion(e.target.value)} />
      <Button type="submit" variant="contained" endIcon={<SendRoundedIcon />} disabled={!question.trim() || change.isPending}>Ask</Button>
    </Stack>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {answer && <Stack gap={1.5} sx={{ p: 2, borderRadius: 3, border: '1px solid var(--af-border)', background: 'var(--af-surface-2)' }}>
      <Typography sx={{ whiteSpace: 'pre-wrap' }}>{answer.answer}</Typography>
      {!!answer.members?.length && <MemberGrid members={answer.members} project />}
      {!!answer.tickets?.length && <Grid columns={['Ticket', 'Status', 'Owners', 'Flags']} rows={answer.tickets.map(t => [ticketLink(t), display(t.status), t.owners.join(', '), flags(t)])} />}
    </Stack>}
  </Panel>;
}

export function ActiveSprintProgress() {
  const records = useRecord<Block[]>('/sprint-progress');
  return <Stack gap={2.5}>
    <Ask />
    <Feedback error={records.error} loading={records.isPending}>
      {!records.data?.length && <EmptyState icon={BoltRoundedIcon} title="No active sprints in your scope" />}
      {records.data?.map(block => <SprintBlock key={block.sprint_id} block={block} />)}
    </Feedback>
    <DailySummary />
  </Stack>;
}
