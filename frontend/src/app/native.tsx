import { Alert, Card, CardContent, CircularProgress, Stack, Typography } from '@mui/material';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { ApiError, api, list } from '../api/client';

export type Actor = { userId: string; name: string; email: string; roles: string[]; permissions: string[] };
export type User = { userId: string; name: string; email: string | null; employeeNo: string; status: string; version: number };
export type Project = { id: string; code: string; name: string; status: string; timezone: string; department_id: string };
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
export type Unit = { id: string; name: string; kind: string; code: string };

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

export function Feedback({ error, loading, children }: { error?: Error | null; loading?: boolean; children?: ReactNode }) {
  if (loading) return <CircularProgress size={24} aria-label="Loading" />;
  if (error instanceof ApiError && error.status === 403) return <Alert severity="warning">You do not have access to this resource.</Alert>;
  if (error instanceof ApiError && error.status === 409) return <Alert severity="warning">This record changed. Reload the latest version before trying again.</Alert>;
  if (error) return <Alert severity="error">{error.message}</Alert>;
  return <>{children}</>;
}

export function Panel({ title, children }: { title?: string; children: ReactNode }) {
  return <Card><CardContent><Stack spacing={2}>
    {title && <Typography variant="h6" component="h2">{title}</Typography>}{children}
  </Stack></CardContent></Card>;
}

export function Status({ value }: { value: string }) {
  return <span className={`status-tag ${value}`}>{display(value)}</span>;
}
