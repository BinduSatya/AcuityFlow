import { Alert, Button, Collapse } from '@mui/material';
import ExpandMoreRoundedIcon from '@mui/icons-material/ExpandMoreRounded';
import InboxOutlinedIcon from '@mui/icons-material/InboxOutlined';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type ComponentType, type CSSProperties, type ReactNode, useId, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, api, list } from '../api/client';

export type Actor = { userId: string; name: string; email: string; roles: string[]; permissions: string[] };
export type User = { userId: string; name: string; email: string | null; employeeNo: string; status: string; version: number };
export type Project = { id: string; code: string; name: string; status: string; timezone: string; department_id: string; version: number; description?: string | null; starts_on?: string | null; ends_on?: string | null };
export type Membership = { id: string; user_id: string; display_name: string; role: string; valid_from: string; valid_to: string | null };
export type WorkStatus = 'open' | 'in_progress' | 'blocked' | 'done' | 'cancelled';
export type WorkItem = {
  id: string; project_id: string; title: string; description: string | null; kind: string;
  status: WorkStatus; version: number; creator_id: string; due_date: string | null;
  archived_at: string | null; requirements: string | null; acceptance_criteria: string | null;
  priority: string | null; severity: string | null; category_id: string | null;
  estimate_minutes: number | null; baseline_estimate_minutes: number | null;
  remaining_minutes: number | null; assignee_ids: string[]; blocked_by_ids: string[]; allowed_statuses: WorkStatus[];
};
export type Sprint = { id: string; name: string; state: 'planned' | 'active' | 'closed'; version: number; start_date: string; end_date: string; capacity_rules?: { goal?: string | null } };
export type Unit = { id: string; name: string; kind: string; code: string; status: string; version: number; parent_id: string | null };

export function can(actor: Actor, permission: string) {
  return actor.permissions.includes(permission);
}

export function display(value: string) {
  return value.replaceAll('_', ' ').replace(/^./, letter => letter.toUpperCase());
}

export function businessDate(timezone?: string) {
  const fields = new Intl.DateTimeFormat('en', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit' })
    .formatToParts(new Date());
  return ['year', 'month', 'day'].map(part => fields.find(field => field.type === part)?.value).join('-');
}

export function sprintElapsed(sprint: Sprint, today: string) {
  const start = Date.parse(sprint.start_date), end = Date.parse(sprint.end_date), now = Date.parse(today);
  const total = Math.max(1, (end - start) / 86400000 + 1);
  const passed = Math.min(total, Math.max(0, (now - start) / 86400000 + 1));
  return { percent: Math.round(passed / total * 100), daysLeft: Math.max(0, Math.round(total - passed)), total: Math.round(total) };
}

export function useRecord<T>(path: string, enabled = true) {
  return useQuery({ queryKey: [path], queryFn: ({ signal }) => api<T>(path, { signal }), enabled });
}

export function useList<T>(path: string, enabled = true) {
  return useQuery({ queryKey: [path], queryFn: ({ signal }) => list<T>(path, signal), enabled });
}

export function useChange() {
  const queries = useQueryClient();
  return useMutation({ mutationFn: (change: () => Promise<unknown>) => change(), onSuccess: () => queries.invalidateQueries() });
}

export type SkeletonVariant = 'overview' | 'work' | 'sprint' | 'repositories' | 'entries' | 'reviews' | 'evidence' | 'integrations' | 'section';

export function SkeletonScreen({ variant = 'section' }: { variant?: SkeletonVariant }) {
  const rows = variant === 'sprint' ? 4 : variant === 'entries' || variant === 'work' || variant === 'evidence' ? 6 : 3;
  const tiles = variant === 'overview' || variant === 'sprint' ? 4 : variant === 'reviews' ? 3 : 0;
  return <div className={`page-skeleton skeleton-${variant}`} aria-busy="true">
    <span className="visually-hidden" role="status">Loading {variant === 'section' ? 'content' : variant}…</span>
    <div aria-hidden="true" className="skeleton-line skeleton-heading" />
    {variant !== 'section' && <div aria-hidden="true" className="skeleton-line skeleton-toolbar" />}
    {tiles > 0 && <div className="skeleton-grid" aria-hidden="true">{Array.from({ length: tiles }, (_, index) => <div key={index} className="skeleton-block" />)}</div>}
    {variant === 'sprint' && <div aria-hidden="true" className="skeleton-block skeleton-chart" />}
    <div className="skeleton-rows" aria-hidden="true">{Array.from({ length: rows }, (_, index) => <div key={index} className="skeleton-line skeleton-row" />)}</div>
  </div>;
}

export function Feedback({ error, loading, children, variant = 'section', onRetry }: { error?: Error | null; loading?: boolean; children?: ReactNode; variant?: SkeletonVariant; onRetry?: () => void }) {
  if (loading) return <SkeletonScreen variant={variant} />;
  if (error instanceof ApiError && error.status === 403) return <Alert severity="warning">You do not have access to this resource.</Alert>;
  if (error instanceof ApiError && error.status === 409) return <Alert severity="warning">This record changed. Reload the latest version before trying again.</Alert>;
  if (error) return <Alert severity="error" action={onRetry && <Button color="inherit" size="small" onClick={onRetry}>Retry</Button>}>{error.message}</Alert>;
  return <>{children}</>;
}

type Icon = ComponentType<{ fontSize?: 'small' | 'inherit' | 'medium' }>;

/** Card section. With `collapsible` the header becomes a dropdown toggle so secondary detail stays out of the way. */
export function Panel({ title, subtitle, icon: IconComponent, badge, action, collapsible = false, defaultOpen = true, children }: {
  title?: ReactNode; subtitle?: ReactNode; icon?: Icon; badge?: ReactNode; action?: ReactNode;
  collapsible?: boolean; defaultOpen?: boolean; children: ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  const expanded = !collapsible || open;
  const heading = <>
    {IconComponent && <span className="section-icon" aria-hidden="true"><IconComponent /></span>}
    <span className="section-titles"><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</span>
    {badge != null && <span className="section-badge">{badge}</span>}
  </>;
  return <section className={`section-card${collapsible ? ' collapsible' : ''}${expanded ? ' open' : ''}`}>
    {title != null && <div className="section-head">
      {collapsible
        ? <button type="button" className="section-toggle" aria-expanded={open} aria-controls={id} onClick={() => setOpen(value => !value)}>
          {heading}<span className="section-chevron" aria-hidden="true"><ExpandMoreRoundedIcon /></span>
        </button>
        : <span className="section-toggle" style={{ cursor: 'default' }}>{heading}</span>}
      {action && <div className="section-action">{action}</div>}
    </div>}
    <Collapse in={expanded} timeout={220}>
      <div id={id} className="section-body" style={title == null ? { paddingTop: 24 } : undefined}>{children}</div>
    </Collapse>
  </section>;
}

export type Tone = 'slate' | 'indigo' | 'sky' | 'emerald' | 'amber' | 'rose' | 'violet' | 'cyan';
export const tone = (value: Tone) => ({ '--tone': `var(--tone-${value})` }) as CSSProperties;

export const statusTone: Record<string, Tone> = {
  open: 'sky', in_progress: 'indigo', blocked: 'rose', done: 'emerald', cancelled: 'slate',
  planned: 'sky', active: 'emerald', closed: 'slate', submitted: 'amber', approved: 'emerald', rejected: 'rose', draft: 'slate',
};

export function StatCard({ label, value, detail, icon: IconComponent, color = 'indigo', to, onClick, selected }: {
  label: string; value: ReactNode; detail?: ReactNode; icon?: Icon; color?: Tone; to?: string; onClick?: () => void; selected?: boolean;
}) {
  const body = <>
    <div className="stat-top"><span className="stat-label">{label}</span>{IconComponent && <span className="stat-icon" aria-hidden="true"><IconComponent /></span>}</div>
    <div className="stat-value num">{value ?? '—'}</div>
    {detail && <div className="stat-detail">{detail}</div>}
  </>;
  const className = `stat-card${selected ? ' selected' : ''}`;
  if (to) return <Link className={className} to={to} style={tone(color)}>{body}</Link>;
  if (onClick) return <button type="button" className={className} onClick={onClick} aria-pressed={selected} style={tone(color)}>{body}</button>;
  return <div className={className} style={tone(color)}>{body}</div>;
}

export function EmptyState({ title, children, icon: IconComponent = InboxOutlinedIcon }: { title: string; children?: ReactNode; icon?: Icon }) {
  return <div className="empty-state"><IconComponent /><strong>{title}</strong>{children && <span>{children}</span>}</div>;
}

export function initials(name: string) {
  return name.split(/[\s._@-]+/).filter(Boolean).slice(0, 2).map(part => part[0]?.toUpperCase()).join('') || '?';
}

export function Avatar({ name, small }: { name: string; small?: boolean }) {
  return <span className={`avatar${small ? ' sm' : ''}`} aria-hidden="true">{initials(name)}</span>;
}

/** Pill-style single-choice filter. */
export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: string; count?: number }[]; onChange: (value: T) => void; label: string;
}) {
  return <div className="segmented" role="radiogroup" aria-label={label}>
    {options.map(option => <button key={option.value} type="button" role="radio" aria-checked={value === option.value}
      className={value === option.value ? 'on' : ''} onClick={() => onChange(option.value)}>
      {option.label}{option.count != null && <span className="count">{option.count}</span>}
    </button>)}
  </div>;
}

export function Status({ value }: { value: string }) {
  return <span className={`status-tag ${value}`}>{display(value)}</span>;
}
