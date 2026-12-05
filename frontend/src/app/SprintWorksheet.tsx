import { Alert, Button, Stack, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { write } from '../api/client';
import { Panel, useChange } from './native';
import GroupsOutlinedIcon from '@mui/icons-material/GroupsOutlined';
import ShowChartRoundedIcon from '@mui/icons-material/ShowChartRounded';
import CategoryOutlinedIcon from '@mui/icons-material/CategoryOutlined';
import ListAltOutlinedIcon from '@mui/icons-material/ListAltOutlined';

export type SheetConfig = {
  working_days: number; holidays: number; activity_days: Record<string, number>; dev_days: number;
  day_minutes: number; defaults: { working_days: number; holidays: number };
};
export type SheetMember = {
  user_id: string; display_name: string; bandwidth_percent: number; planned_leave_days: number;
  unplanned_leave_days: number; leave_source: 'sheet' | 'approved_leave'; plan_version: number | null;
  available_minutes: number; estimated_minutes: number; burned_minutes: number;
};
export type SheetRow = {
  item_id: string; title: string; category: string; status: string; github_issue_number: number | null;
  github_repository: string | null; user_id: string | null; owner: string; estimated_minutes: number | null;
  burned_minutes: number | null; first_row: boolean;
};
export type SheetCategory = {
  category: string; total: number; closed: number; spilled_over: number; dropped_hold: number;
  burned_minutes: number; estimated_minutes: number; closed_percent: number | null;
};
export type WorkSheet = {
  config: SheetConfig; members: SheetMember[]; available_minutes: number; estimated_minutes: number;
  burned_minutes: number; rows: SheetRow[]; categories: SheetCategory[];
  header_editable: boolean; can_edit_bandwidth: boolean; can_edit_leave: boolean;
};
export type BurndownDay = {
  business_date: string; working_day: boolean; ideal_minutes: number | null; burned_minutes: number | null;
  actual_remaining_minutes: number | null; remaining_minutes: number | null;
};

export const activityLabels: Record<string, string> = {
  others: 'Others', estimation: 'Ticket Estimation & Finalization', release: 'Release', pr: 'PR', training: 'Training',
};
const hours = (minutes: number | null | undefined) => minutes == null ? '—' : String(Math.round(minutes / 6) / 10);
const days = (value: number) => String(Math.round(value * 100) / 100);

function Table({ head, body }: { head: React.ReactNode[]; body: React.ReactNode[][] }) {
  return <div className="table-scroll"><table className="workspace-table sprint-sheet">
    <thead><tr>{head.map((cell, i) => <th key={i} scope="col">{cell}</th>)}</tr></thead>
    <tbody>{body.map((row, r) => <tr key={r}>{row.map((cell, c) => c === 0 ? <th key={c} scope="row">{cell}</th> : <td key={c}>{cell}</td>)}</tr>)}</tbody>
  </table></div>;
}

/** Working Days | Holidays | Sprint Dev Days | Others | Estimation | Release | PR | Training. */
function SheetHeader({ sprintId, version, config, editable }: { sprintId: string; version: number; config: SheetConfig; editable: boolean }) {
  const [working, setWorking] = useState(String(config.working_days));
  const [holidays, setHolidays] = useState(String(config.holidays));
  const [activities, setActivities] = useState(() => Object.fromEntries(Object.keys(activityLabels).map(k => [k, String(config.activity_days[k] ?? 0)])));
  const change = useChange();
  const planned = Object.values(activities).reduce((sum, v) => sum + (Number(v) || 0), 0);
  const devDays = editable ? Math.max(0, Number(working) - Number(holidays) - planned) : config.dev_days;
  const field = (value: string, set: (v: string) => void, label: string) => editable
    ? <TextField size="small" type="number" value={value} onChange={e => set(e.target.value)} slotProps={{ htmlInput: { min: 0, step: 0.5, 'aria-label': label } }} sx={{ width: 90 }} />
    : days(Number(value));
  return <Stack gap={1}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Table head={['Working Days', 'Holidays', 'Sprint Dev Days', ...Object.values(activityLabels)]} body={[[
      field(working, setWorking, 'Working days'), field(holidays, setHolidays, 'Holidays'), <strong>{days(devDays)}</strong>,
      ...Object.entries(activityLabels).map(([key, label]) => field(activities[key], v => setActivities({ ...activities, [key]: v }), label)),
    ]]} />
    {editable ? <Stack direction="row" gap={1} alignItems="center">
      <Button variant="contained" disabled={change.isPending || devDays < 0} onClick={() => change.mutate(() => write(`/sprints/${sprintId}/sheet-configuration`, 'PUT', {
        version, working_days: Number(working), holidays: Number(holidays),
        activity_days: Object.fromEntries(Object.entries(activities).map(([k, v]) => [k, Number(v) || 0])),
      }))}>Save sprint header</Button>
      <Typography variant="body2">Values are in days. Admins and managers can change them until the sprint's first day. Calendar default: {config.defaults.working_days} working days, {config.defaults.holidays} holidays.</Typography>
    </Stack> : <Typography variant="body2">Values are in days. Sprint Dev Days = Working Days − Holidays − planned activities.</Typography>}
  </Stack>;
}

function PlanCell({ sprintId, member, field, value, max }: { sprintId: string; member: SheetMember; field: string; value: number; max: number }) {
  const [draft, setDraft] = useState(String(value));
  const change = useChange();
  const save = () => {
    const next = Number(draft);
    if (draft === '' || Number.isNaN(next) || next === value) return;
    change.mutate(() => write(`/sprints/${sprintId}/member-plans/${member.user_id}`, 'PUT', { version: member.plan_version, [field]: next }));
  };
  return <Stack gap={0.5}>
    <TextField size="small" type="number" value={draft} onChange={e => setDraft(e.target.value)} onBlur={save}
      onKeyDown={e => { if (e.key === 'Enter') save(); }}
      slotProps={{ htmlInput: { min: 0, max, step: field === 'bandwidth_percent' ? 5 : 0.5, 'aria-label': `${member.display_name} ${field.replaceAll('_', ' ')}` } }} sx={{ width: 90 }} />
    {change.error && <Typography variant="caption" color="error">{change.error.message}</Typography>}
  </Stack>;
}

/** Per-member bandwidth, leave and hours, laid out with one column per member as in the sheet. */
function MemberSheet({ sprintId, sheet }: { sprintId: string; sheet: WorkSheet }) {
  const members = sheet.members;
  const total = (pick: (m: SheetMember) => number) => members.reduce((sum, m) => sum + pick(m), 0);
  const editable = (field: string, member: SheetMember, value: number, max: number, text: string) =>
    (field === 'bandwidth_percent' ? sheet.can_edit_bandwidth : sheet.can_edit_leave)
      ? <PlanCell key={`${member.user_id}-${field}-${value}`} sprintId={sprintId} member={member} field={field} value={value} max={max} />
      : text;
  return <Stack gap={1}>
    <Table head={['', 'Total', ...members.map(m => m.display_name)]} body={[
      ['Bandwidth %', '', ...members.map(m => editable('bandwidth_percent', m, m.bandwidth_percent, 100, `${m.bandwidth_percent}%`))],
      ['Planned leaves (days)', days(total(m => m.planned_leave_days)), ...members.map(m => editable('planned_leave_days', m, m.planned_leave_days, 367, days(m.planned_leave_days)))],
      ['Unplanned leaves (days)', days(total(m => m.unplanned_leave_days)), ...members.map(m => editable('unplanned_leave_days', m, m.unplanned_leave_days, 367, days(m.unplanned_leave_days)))],
      ['Total hours available', <strong>{hours(sheet.available_minutes)}</strong>, ...members.map(m => hours(m.available_minutes))],
      ['Total hours estimated', hours(total(m => m.estimated_minutes)), ...members.map(m => hours(m.estimated_minutes))],
      ['Total hours burned', hours(total(m => m.burned_minutes)), ...members.map(m => hours(m.burned_minutes))],
    ]} />
    <Typography variant="body2" color="text.secondary">
      Hours available = (Sprint Dev Days − planned leave − unplanned leave) × {sheet.config.day_minutes / 60} h × bandwidth.
      Leave starts from approved leave requests and can be overridden here. Estimated and burned hours come from each GitHub issue title (HRS burned/estimated per assignee).
    </Typography>
  </Stack>;
}

function CapacityBars({ members }: { members: SheetMember[] }) {
  if (!members.length) return <Typography variant="body2" color="text.secondary">No member capacity is available for this sprint.</Typography>;
  const max = Math.max(1, ...members.flatMap(member => [member.available_minutes, member.estimated_minutes]));
  return <div className="capacity-chart" aria-label="Available capacity compared with estimated work by member">
    <div className="capacity-chart-legend"><span className="capacity-key available" />Available hours <span className="capacity-key estimated" />Estimated hours</div>
    {members.map(member => <div className="capacity-row" key={member.user_id}>
      <strong>{member.display_name}</strong>
      <div className="capacity-bars" role="img" aria-label={`${member.display_name}: ${hours(member.available_minutes)} available hours, ${hours(member.estimated_minutes)} estimated hours${member.estimated_minutes > member.available_minutes ? ', over capacity' : ''}`}>
        <span className="capacity-bar available" style={{ width: `${member.available_minutes / max * 100}%` }} />
        <span className="capacity-bar estimated" style={{ width: `${member.estimated_minutes / max * 100}%` }} />
      </div>
      <span className={member.estimated_minutes > member.available_minutes ? 'capacity-over' : ''}>{hours(member.estimated_minutes)} / {hours(member.available_minutes)} h{member.estimated_minutes > member.available_minutes ? ' · over' : ''}</span>
    </div>)}
  </div>;
}

function CategorySheet({ categories }: { categories: SheetCategory[] }) {
  const shown = categories.filter(c => c.total || c.category === 'Total');
  const row = (label: string, pick: (c: SheetCategory) => React.ReactNode) => [label, ...shown.map(pick)];
  return <Table head={['', ...shown.map(c => c.category)]} body={[
    row('Total', c => c.total), row('Closed', c => c.closed), row('Spilled over / open', c => c.spilled_over),
    row('Dropped/Hold', c => c.dropped_hold), row('Hours burned', c => hours(c.burned_minutes)),
    row('Estimated hrs', c => hours(c.estimated_minutes)), row('% of tickets closed', c => c.closed_percent == null ? '—' : `${c.closed_percent}%`),
  ]} />;
}

const SERIES = [
  { key: 'ideal_minutes', label: 'Ideal capacity remaining', color: 'var(--tone-amber)', dash: '6 4' },
  { key: 'actual_remaining_minutes', label: 'Actual capacity remaining', color: 'var(--af-brand)', dash: undefined },
] as const;

/** Existing API series represents available capacity minus hours burned, not estimated work remaining. */
export function BurndownChart({ rows }: { rows: BurndownDay[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const [visible, setVisible] = useState<Record<string, boolean>>({ ideal_minutes: true, actual_remaining_minutes: true });
  const displayed = SERIES.filter(series => visible[series.key]);
  const width = 640, height = 220, left = 44, right = 120, top = 16, bottom = 28;
  const max = Math.max(60, ...rows.flatMap(r => SERIES.map(s => r[s.key] ?? 0)));
  const x = (i: number) => left + i * (width - left - right) / Math.max(1, rows.length - 1);
  const y = (v: number) => top + (1 - v / max) * (height - top - bottom);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map(f => f * max);
  if (!rows.length) return <Typography>No sprint days to chart yet.</Typography>;
  const point = hover == null ? null : rows[hover];
  return <Stack gap={1}>
    <Stack direction="row" gap={2} role="group" aria-label="Chart series">
      {SERIES.map(s => <button key={s.key} className="chart-legend-button" aria-pressed={visible[s.key]} onClick={() => setVisible(previous => ({ ...previous, [s.key]: !previous[s.key] }))}>
        <svg width="24" height="8" aria-hidden="true"><line x1="0" y1="4" x2="24" y2="4" stroke={s.color} strokeWidth="2" strokeDasharray={s.dash} /></svg>
        <Typography variant="body2">{s.label}</Typography>
      </button>)}
    </Stack>
    <div className="burndown-chart" style={{ position: 'relative' }}>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Capacity remaining by sprint day; use the date control below for exact values" style={{ height: 240 }}
        onMouseLeave={() => setHover(null)}
        onMouseMove={event => {
          const box = event.currentTarget.getBoundingClientRect();
          const px = (event.clientX - box.left) * width / box.width;
          const index = Math.round((px - left) / ((width - left - right) / Math.max(1, rows.length - 1)));
          setHover(Math.min(rows.length - 1, Math.max(0, index)));
        }}>
        <defs><linearGradient id="burn-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--af-brand)" stopOpacity=".22" /><stop offset="100%" stopColor="var(--af-brand)" stopOpacity="0" /></linearGradient></defs>
        {ticks.map(t => <g key={t}>
          <line x1={left} x2={width - right} y1={y(t)} y2={y(t)} className="chart-axis" strokeDasharray={t ? '2 4' : undefined} />
          <text x={left - 6} y={y(t) + 4} textAnchor="end" fontSize="11" fill="var(--af-secondary)">{Math.round(t / 60)} h</text>
        </g>)}
        {[0, rows.length - 1].map(i => <text key={i} x={x(i)} y={height - 8} textAnchor={i ? 'end' : 'start'} fontSize="11" fill="var(--af-secondary)">{rows[i].business_date}</text>)}
        {displayed.map(s => {
          const points = rows.flatMap((r, i) => r[s.key] == null ? [] : [[x(i), y(r[s.key] as number), i] as const]);
          const last = points.at(-1);
          return <g key={s.key}>
            {s.key === 'actual_remaining_minutes' && points.length > 1 && <polygon points={`${points[0][0]},${y(0)} ${points.map(([px, py]) => `${px},${py}`).join(' ')} ${points.at(-1)![0]},${y(0)}`} fill="url(#burn-fill)" />}
            <polyline points={points.map(([px, py]) => `${px},${py}`).join(' ')} fill="none" stroke={s.color} strokeWidth="2.5" strokeLinecap="round" strokeDasharray={s.dash} strokeLinejoin="round" />
            {last && <>
              <circle cx={last[0]} cy={last[1]} r="4" fill={s.color} stroke="var(--af-surface)" strokeWidth="2" />
              <text x={last[0] + 8} y={last[1] + 4} fontSize="11" fill="var(--af-text)">{s.label} {hours(rows[last[2]][s.key])} h</text>
            </>}
          </g>;
        })}
        {point && hover != null && <g pointerEvents="none">
          <line x1={x(hover)} x2={x(hover)} y1={top} y2={height - bottom} stroke="var(--af-secondary)" strokeWidth="1" />
          {displayed.map(s => point[s.key] == null ? null : <circle key={s.key} cx={x(hover)} cy={y(point[s.key] as number)} r="4" fill={s.color} stroke="var(--af-surface)" strokeWidth="2" />)}
        </g>}
      </svg>
      {point && hover != null && <div role="status" style={{ position: 'absolute', top: 8, left: `${Math.min(70, x(hover) / width * 100)}%`, background: 'var(--af-surface)', border: '1px solid var(--af-border)', borderRadius: 10, padding: '8px 12px', fontSize: 12, lineHeight: 1.6, pointerEvents: 'none', boxShadow: 'var(--af-shadow-lift)' }}>
        <strong>{point.business_date}</strong>{!point.working_day && ' (non-working)'}<br />
        Ideal capacity remaining: {hours(point.ideal_minutes)} h<br />
        Actual capacity remaining: {hours(point.actual_remaining_minutes)} h<br />
        Burned to date: {hours(point.burned_minutes)} h
      </div>}
    </div>
    <label className="chart-date-control">Inspect date: <strong>{rows[hover ?? 0].business_date}</strong>
      <input type="range" min={0} max={rows.length - 1} value={hover ?? 0} onChange={event => setHover(Number(event.target.value))} aria-label="Inspect sprint date" aria-valuetext={`${rows[hover ?? 0].business_date}, ideal capacity ${hours(rows[hover ?? 0].ideal_minutes)} hours, actual capacity ${hours(rows[hover ?? 0].actual_remaining_minutes)} hours`} />
    </label>
  </Stack>;
}

function TicketSheet({ rows, members }: { rows: SheetRow[]; members: SheetMember[] }) {
  return <Table head={['Category', 'Ticket', 'Status', 'Owner', 'GitHub issue', 'Est. hrs', 'Burned hrs', ...members.map(m => m.display_name)]}
    body={rows.map(r => [
      r.first_row ? r.category : '',
      r.first_row ? <Link to={`/work-items/${r.item_id}`}>{r.title}</Link> : '',
      r.first_row ? r.status : '',
      r.owner,
      r.github_issue_number && r.github_repository ? <a href={`https://github.com/${r.github_repository}/issues/${r.github_issue_number}`}>#{r.github_issue_number}</a> : '—',
      hours(r.estimated_minutes), hours(r.burned_minutes),
      ...members.map(m => String(m.user_id) === String(r.user_id) ? hours(r.burned_minutes) : ''),
    ])} />;
}

export function SprintWorksheet({ sprintId, version, sheet, days: series }: { sprintId: string; version: number; sheet: WorkSheet; days: BurndownDay[] }) {
  return <Stack gap={2.5}>
    <Panel title="Capacity consumption" icon={ShowChartRoundedIcon}
      subtitle={`The existing series starts at ${hours(sheet.available_minutes)} h available capacity and subtracts burned hours. It does not represent remaining ticket estimates. Inspect dates with the control below.`}>
      <BurndownChart rows={series} />
    </Panel>
    <Panel title="Team capacity" subtitle="Available hours versus estimated ticket hours, followed by working-day and leave details" icon={GroupsOutlinedIcon} badge={`${hours(sheet.available_minutes)} h`} collapsible>
      <CapacityBars members={sheet.members} />
      <SheetHeader key={`${version}-${sheet.header_editable}`} sprintId={sprintId} version={version} config={sheet.config} editable={sheet.header_editable} />
      <MemberSheet sprintId={sprintId} sheet={sheet} />
    </Panel>
    <Panel title="Tickets by category" icon={CategoryOutlinedIcon} collapsible defaultOpen={false}><CategorySheet categories={sheet.categories} /></Panel>
    <Panel title="Tickets and team members" subtitle="Estimated and burned hours per ticket and person" icon={ListAltOutlinedIcon} badge={sheet.rows.filter(r => r.first_row).length} collapsible defaultOpen={false}><TicketSheet rows={sheet.rows} members={sheet.members} /></Panel>
  </Stack>;
}
