import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Menu, MenuItem, Stack, TextField } from '@mui/material';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { write } from '../api/client';
import { type Project, type Unit, type User, businessDate, EmptyState, Panel, Status, useChange, useList, useRecord } from './native';
import AccountTreeOutlinedIcon from '@mui/icons-material/AccountTreeOutlined';

type Settings = { revision: number; config: { name: string; timezone: string; working_minutes_per_day: number; weekdays: number[]; effective_date: string | null } };
type UnitMembership = { id: string; user_id: string; display_name: string; role: string; version: number; valid_from: string; valid_to: string | null };

function data(event: FormEvent<HTMLFormElement>) { event.preventDefault(); return new FormData(event.currentTarget); }
function value(form: FormData, key: string) { return String(form.get(key) || '').trim(); }
function Person({ users, name = 'user_id' }: { users: User[]; name?: string }) {
  return <TextField select required name={name} label="Person" defaultValue="" sx={{ minWidth: 200 }}><MenuItem value="">Select a person</MenuItem>{users.map(user => <MenuItem key={user.userId} value={user.userId}>{user.name}</MenuItem>)}</TextField>;
}

type UnitAction = 'edit' | 'lead' | 'member' | 'members' | 'archive';
const unitActionLabels: Record<UnitAction, string> = { edit: 'Edit details', lead: 'Assign lead', member: 'Add team member', members: 'View members', archive: 'Remove (archive)' };

/** Unit list where clicking a unit opens a menu of the actions available for it. */
export function UnitActions({ units, users }: { units: Unit[]; users: User[] }) {
  const change = useChange();
  const [menu, setMenu] = useState<{ anchor: HTMLElement; unit: Unit } | null>(null);
  const [pending, setPending] = useState<{ unit: Unit; action: UnitAction } | null>(null);
  const unit = pending?.unit;
  const memberships = useRecord<UnitMembership[]>(unit ? `/org-units/${unit.id}/memberships?history=true` : '/org-units/none/memberships', pending?.action === 'members');
  const activeUsers = users.filter(user => user.status === 'active');
  const departments = units.filter(item => item.kind === 'department' && item.status === 'active');
  const close = () => setPending(null);
  const run = (path: string, method: string, body: unknown) => change.mutate(async () => { await write(path, method, body); close(); });
  const actionsFor = (item: Unit): UnitAction[] => item.status !== 'active' ? [] : [
    'edit', ...(item.kind === 'department' ? ['lead' as const] : []), ...(item.kind === 'team' ? ['member' as const] : []),
    ...(item.kind !== 'department' ? ['members' as const] : []), 'archive',
  ];

  return <>
    {!units.length && <EmptyState icon={AccountTreeOutlinedIcon} title="No units yet" />}
    <div className="list">{units.map(item => <button type="button" className="list-row" key={item.id} aria-haspopup="menu" onClick={event => setMenu({ anchor: event.currentTarget, unit: item })}>
      <span className="row-icon"><AccountTreeOutlinedIcon /></span><span className="grow"><div className="title">{item.name}</div><div className="sub">{item.code}{item.status !== 'active' && ` · ${item.status}`}</div></span><Status value={item.kind} />
    </button>)}</div>
    <Menu anchorEl={menu?.anchor} open={!!menu} onClose={() => setMenu(null)}>
      {menu && actionsFor(menu.unit).map(action => <MenuItem key={action} sx={action === 'archive' ? { color: 'warning.main' } : undefined} onClick={() => { setPending({ unit: menu.unit, action }); setMenu(null); }}>{unitActionLabels[action]}</MenuItem>)}
      {menu && !actionsFor(menu.unit).length && <MenuItem disabled>No actions for archived units</MenuItem>}
    </Menu>
    <Dialog open={!!pending} onClose={close} fullWidth maxWidth="xs">
      {pending && unit && <form onSubmit={event => {
        const form = data(event);
        if (pending.action === 'edit') run(`/org-units/${unit.id}`, 'PATCH', { version: unit.version, code: value(form, 'code'), name: value(form, 'name'), ...(unit.kind === 'team' ? { parent_id: value(form, 'parent_id') } : {}) });
        else if (pending.action === 'lead') run(`/departments/${unit.id}/lead`, 'POST', { user_id: value(form, 'user_id') });
        else if (pending.action === 'member') run(`/teams/${unit.id}/memberships`, 'POST', { user_id: value(form, 'user_id') });
        else if (pending.action === 'archive') run(`/org-units/${unit.id}/archive`, 'POST', { version: unit.version, reason: value(form, 'reason') });
        else close();
      }}>
        <DialogTitle>{unitActionLabels[pending.action]} · {unit.name}</DialogTitle>
        <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
          {change.error && <Alert severity="error">{change.error.message}</Alert>}
          {pending.action === 'edit' && <><TextField required name="code" label="Code" defaultValue={unit.code} /><TextField required name="name" label="Name" defaultValue={unit.name} />
            {unit.kind === 'team' && <TextField select required name="parent_id" label="Parent department" defaultValue={unit.parent_id || ''}>{departments.map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField>}</>}
          {(pending.action === 'lead' || pending.action === 'member') && <Person users={activeUsers} />}
          {pending.action === 'archive' && <TextField autoFocus required name="reason" label="Reason" />}
          {pending.action === 'members' && <>
            {memberships.error && <Alert severity="error">{memberships.error.message}</Alert>}
            {memberships.data?.filter(item => !item.valid_to || new Date(item.valid_to) > new Date()).map(item => <Stack key={item.id} direction="row" alignItems="center" justifyContent="space-between" spacing={1}><span>{item.display_name} · {item.role}</span><Button size="small" disabled={change.isPending} onClick={() => change.mutate(async () => { await write(`/memberships/${item.id}/end`, 'POST', { version: item.version, reason: 'Ended by administrator' }); await memberships.refetch(); })}>End membership</Button></Stack>)}
            {memberships.data && !memberships.data.some(item => !item.valid_to || new Date(item.valid_to) > new Date()) && <span>No current members.</span>}
          </>}
        </Stack></DialogContent>
        <DialogActions><Button onClick={close}>{pending.action === 'members' ? 'Close' : 'Cancel'}</Button>
          {pending.action !== 'members' && <Button type="submit" variant="contained" color={pending.action === 'archive' ? 'warning' : 'primary'} disabled={change.isPending}>Confirm</Button>}</DialogActions>
      </form>}
    </Dialog>
  </>;
}

export default function OrgManagement({ units, users }: { units: Unit[]; users: User[] }) {
  const projects = useList<Project>('/projects');
  const settings = useRecord<Settings>('/company/settings');
  const change = useChange();
  const [projectId, setProjectId] = useState('');
  const project = projects.data?.find(item => item.id === projectId);
  const activeUsers = users.filter(user => user.status === 'active');
  const departments = units.filter(item => item.kind === 'department' && item.status === 'active');
  const designations = units.filter(item => item.kind === 'designation' && item.status === 'active');
  const submit = (path: string, method: string, body: unknown) => change.mutate(() => write(path, method, body));

  return <Stack spacing={3}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {designations.length > 0 && <Panel title="Designations" subtitle="Assign a designation to a person" collapsible defaultOpen={false}>
      <Stack component="form" direction={{ xs: 'column', md: 'row' }} spacing={1} onSubmit={event => { const form = data(event); submit(`/users/${value(form, 'user_id')}/designation`, 'POST', { designation_id: value(form, 'designation_id') }); }}><Person users={activeUsers} /><TextField select required name="designation_id" label="Designation" defaultValue="" sx={{ minWidth: 180 }}>{designations.map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField><Button type="submit" disabled={change.isPending}>Assign designation</Button></Stack>
    </Panel>}
    <Panel title="Manage projects" subtitle="Edit, archive, and assign a manager" collapsible defaultOpen={false}>
      <Stack spacing={2}>
        {projects.error && <Alert severity="error">{projects.error.message}</Alert>}
        <TextField select label="Project" value={projectId} onChange={event => setProjectId(event.target.value)} sx={{ maxWidth: 360 }}><MenuItem value="">Select a project</MenuItem>{projects.data?.map(item => <MenuItem key={item.id} value={item.id}>{item.name} ({item.status})</MenuItem>)}</TextField>
        {project && <>
          <Stack key={`${project.id}:${project.version}`} component="form" spacing={1} onSubmit={event => { const form = data(event); submit(`/projects/${project.id}`, 'PATCH', { version: project.version, code: value(form, 'code'), name: value(form, 'name'), description: value(form, 'description') || null, timezone: value(form, 'timezone'), department_id: value(form, 'department_id'), starts_on: value(form, 'starts_on') || null, ends_on: value(form, 'ends_on') || null }); }}>
            <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}><TextField required name="code" label="Code" defaultValue={project.code} /><TextField required name="name" label="Name" defaultValue={project.name} /><TextField required name="timezone" label="Timezone" defaultValue={project.timezone} /></Stack>
            <TextField name="description" label="Description" defaultValue={project.description || ''} multiline />
            <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}><TextField select required name="department_id" label="Department" defaultValue={project.department_id} sx={{ minWidth: 180 }}>{departments.map(item => <MenuItem key={item.id} value={item.id}>{item.name}</MenuItem>)}</TextField><TextField name="starts_on" label="Start date" type="date" slotProps={{ inputLabel: { shrink: true } }} defaultValue={project.starts_on || ''} /><TextField name="ends_on" label="End date" type="date" slotProps={{ inputLabel: { shrink: true } }} defaultValue={project.ends_on || ''} /></Stack>
            <Button type="submit" disabled={project.status !== 'active' || change.isPending} sx={{ alignSelf: 'flex-start' }}>Save project</Button>
          </Stack>
          <Stack component="form" direction={{ xs: 'column', md: 'row' }} spacing={1} onSubmit={event => { const form = data(event); submit(`/projects/${project.id}/manager`, 'POST', { user_id: value(form, 'user_id') }); }}><Person users={activeUsers} /><Button type="submit" disabled={project.status !== 'active' || change.isPending}>Assign manager</Button></Stack>
          <Stack component="form" direction={{ xs: 'column', md: 'row' }} spacing={1} onSubmit={event => { const form = data(event); submit(`/projects/${project.id}/archive`, 'POST', { version: project.version, reason: value(form, 'reason') }); }}><TextField required name="reason" label="Archive reason" /><Button type="submit" color="warning" disabled={project.status !== 'active' || change.isPending}>Archive project</Button></Stack>
        </>}
      </Stack>
    </Panel>
    <Panel title="Company settings" subtitle="Name, timezone, and working defaults" collapsible defaultOpen={false}>
      {settings.error && <Alert severity="error">{settings.error.message}</Alert>}
      {settings.data && <Stack key={settings.data.revision} component="form" spacing={1} onSubmit={event => { const form = data(event); submit('/company/settings', 'PUT', { name: value(form, 'name'), timezone: value(form, 'timezone'), working_minutes_per_day: Number(value(form, 'working_minutes_per_day')), weekdays: value(form, 'weekdays').split(',').map(Number), effective_date: value(form, 'effective_date') }); }}>
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}><TextField required name="name" label="Company name" defaultValue={settings.data.config.name} /><TextField required name="timezone" label="Timezone" defaultValue={settings.data.config.timezone} /><TextField required name="working_minutes_per_day" label="Work minutes per day" type="number" defaultValue={settings.data.config.working_minutes_per_day} /></Stack>
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}><TextField required name="weekdays" label="Working weekdays (1–7, comma separated)" defaultValue={settings.data.config.weekdays.join(',')} /><TextField required name="effective_date" label="Effective date" type="date" slotProps={{ inputLabel: { shrink: true } }} defaultValue={businessDate(settings.data.config.timezone)} /><Button type="submit" disabled={change.isPending}>Save settings</Button></Stack>
      </Stack>}
    </Panel>
  </Stack>;
}
