import { Alert, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, InputAdornment, Menu, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { write } from '../api/client';
import { type Actor, type Membership, type Project, type Unit, type User, Avatar, can, EmptyState, Feedback, Panel, Status, useChange, useList, useRecord } from './native';
import { UnitActions } from './OrgManagement';
import AccountTreeOutlinedIcon from '@mui/icons-material/AccountTreeOutlined';
import AdminPanelSettingsOutlinedIcon from '@mui/icons-material/AdminPanelSettingsOutlined';
import BadgeOutlinedIcon from '@mui/icons-material/BadgeOutlined';
import CreateNewFolderOutlinedIcon from '@mui/icons-material/CreateNewFolderOutlined';
import GroupsOutlinedIcon from '@mui/icons-material/GroupsOutlined';
import PersonAddAltOutlinedIcon from '@mui/icons-material/PersonAddAltOutlined';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import SwapHorizRoundedIcon from '@mui/icons-material/SwapHorizRounded';
import OrgManagement from './OrgManagement';

type CredentialDelivery = 'LOCAL_ONLY' | 'EMAIL_SENT' | 'EMAIL_FAILED';

type Role = { code: string; name: string; system: boolean; active: boolean; permissions: string[]; version: number };
type Handover = {
  id: string; project_id: string | null; unit_id: string | null; incoming_id: string;
  outgoing_id: string; state: string; reason: string; created_at: string;
};
type PersonAction = 'reset' | 'status';

function fields(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  return new FormData(event.currentTarget);
}

function formText(data: FormData, name: string) {
  return String(data.get(name) || '').trim();
}

function UserSelect({ users, name, label }: { users: User[]; name: string; label: string }) {
  return <TextField name={name} select required label={label} defaultValue="" sx={{ minWidth: 200 }}>
    <MenuItem value="">Select a person</MenuItem>
    {users.map(user => <MenuItem key={user.userId} value={user.userId}>{user.name} · {user.employeeNo}</MenuItem>)}
  </TextField>;
}

function AdminPeople({ actor, users, units }: { actor: Actor; users: User[]; units: Unit[] }) {
  const roles = useRecord<Role[]>('/roles', can(actor, 'rbac.manage'));
  const change = useChange();
  const [credential, setCredential] = useState<{ token: string; delivery: CredentialDelivery } | null>(null);
  const [editRole, setEditRole] = useState('');
  const [unitKind, setUnitKind] = useState('department');
  const active = users.filter(user => user.status === 'active');
  const departments = units.filter(unit => unit.kind === 'department' && unit.status === 'active');
  const role = roles.data?.find(row => row.code === editRole);
  const [menu, setMenu] = useState<{ anchor: HTMLElement; user: User } | null>(null);
  const [pending, setPending] = useState<{ user: User; action: PersonAction } | null>(null);
  const [query, setQuery] = useState('');

  function clearCredential() { setCredential(null); }

  return <Stack spacing={2}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {roles.error && <Alert severity="error">{roles.error.message}</Alert>}
    {credential?.delivery === 'EMAIL_SENT' && <Alert severity="success" onClose={clearCredential}>Email sent.</Alert>}
    {credential && credential.delivery !== 'EMAIL_SENT' && <Alert severity={credential.delivery === 'EMAIL_FAILED' ? 'warning' : 'info'} onClose={clearCredential}>
      {credential.delivery === 'EMAIL_FAILED' && 'The email could not be sent. '}
      Share this one-time token privately. <code className="breakable">{credential.token}</code>
    </Alert>}
    <Panel title="Invite a person" subtitle="Send an invitation with a starting role" icon={PersonAddAltOutlinedIcon} collapsible defaultOpen={false}>
      {can(actor, 'rbac.manage') && <Stack component="form" spacing={2} onSubmit={event => {
        const data = fields(event);
        clearCredential();
        change.mutate(async () => {
          const result = await write<{ invitationToken: string; delivery: CredentialDelivery }>('/invitations', 'POST', {
            email: formText(data, 'email'), display_name: formText(data, 'display_name'), employee_no: formText(data, 'employee_no'),
            role_code: formText(data, 'role_code'), reason: formText(data, 'reason'),
          });
          setCredential({ token: result.invitationToken, delivery: result.delivery });
        });
      }}>
        <Stack direction={{ xs: 'column', lg: 'row' }} spacing={2}>
          <TextField label="Name" name="display_name" required /><TextField label="Email" name="email" type="email" required />
          <TextField label="Employee number" name="employee_no" required />
          <TextField select label="Role" name="role_code" defaultValue="EMPLOYEE" sx={{ minWidth: 170 }}>
            {Array.from(new Set(['EMPLOYEE', 'MANAGER', 'ADMIN', ...(roles.data || []).filter(item => item.active).map(item => item.code)])).map(code => <MenuItem key={code} value={code}>{code}</MenuItem>)}
          </TextField>
        </Stack>
        <TextField label="Reason" name="reason" required />
        <Button type="submit" variant="contained" sx={{ alignSelf: 'flex-start' }} disabled={change.isPending}>Create invitation</Button>
      </Stack>}
    </Panel>
    <Panel title="People directory" subtitle="Everyone with an account" icon={BadgeOutlinedIcon} badge={users.length} collapsible defaultOpen={false}>
      {users.length > 6 && <TextField size="small" placeholder="Search by name, number or email" value={query} onChange={event => setQuery(event.target.value)}
        slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchRoundedIcon fontSize="small" /></InputAdornment> }, htmlInput: { 'aria-label': 'Search people' } }} />}
      {!users.length && <EmptyState title="No people to display" />}
      <div className="list" style={{ maxHeight: 420, overflowY: 'auto' }}>{users.filter(user => `${user.name} ${user.employeeNo} ${user.email || ''}`.toLowerCase().includes(query.toLowerCase())).map(user => <button type="button" className="list-row" key={user.userId} aria-haspopup="menu" onClick={event => setMenu({ anchor: event.currentTarget, user })}>
        <Avatar name={user.name} small /><span className="grow"><div className="title">{user.name}</div><div className="sub">{user.employeeNo}{user.email && ` · ${user.email}`}</div></span><Status value={user.status} />
      </button>)}</div>
      <Menu anchorEl={menu?.anchor} open={!!menu} onClose={() => setMenu(null)}>
        {menu?.user.status === 'active' && <MenuItem onClick={() => { setPending({ user: menu.user, action: 'reset' }); setMenu(null); }}>Issue reset token</MenuItem>}
        {menu && ['active', 'inactive'].includes(menu.user.status) && menu.user.userId !== actor.userId && <MenuItem onClick={() => { setPending({ user: menu.user, action: 'status' }); setMenu(null); }} sx={{ color: menu.user.status === 'inactive' ? undefined : 'warning.main' }}>{menu.user.status === 'inactive' ? 'Reactivate account' : 'Remove (disable) account'}</MenuItem>}
        {menu && !(menu.user.status === 'active' || (menu.user.status === 'inactive' && menu.user.userId !== actor.userId)) && <MenuItem disabled>No actions available</MenuItem>}
      </Menu>
      <Dialog open={!!pending} onClose={() => setPending(null)} fullWidth maxWidth="xs">
        {pending && <form onSubmit={event => {
          const data = fields(event);
          const { user, action } = pending;
          const reason = formText(data, 'reason');
          clearCredential();
          setPending(null);
          change.mutate(async () => {
            if (action === 'reset') {
              const result = await write<{ resetToken: string; delivery: CredentialDelivery }>(`/users/${user.userId}/reset-token`, 'POST', { reason });
              setCredential({ token: result.resetToken, delivery: result.delivery });
            } else {
              await write(`/users/${user.userId}/status`, 'PATCH', { status: user.status === 'inactive' ? 'active' : 'inactive', version: user.version, reason });
            }
          });
        }}>
          <DialogTitle>{pending.action === 'reset' ? 'Issue reset token' : pending.user.status === 'inactive' ? 'Reactivate account' : 'Remove (disable) account'} · {pending.user.name}</DialogTitle>
          <DialogContent><TextField autoFocus required fullWidth label="Reason" name="reason" sx={{ mt: 1 }} /></DialogContent>
          <DialogActions><Button onClick={() => setPending(null)}>Cancel</Button><Button type="submit" variant="contained" color={pending.action === 'status' && pending.user.status !== 'inactive' ? 'warning' : 'primary'}>Confirm</Button></DialogActions>
        </form>}
      </Dialog>
    </Panel>
    <Panel title="Organizational units" subtitle="Departments, teams and designations" icon={AccountTreeOutlinedIcon} badge={units.length} collapsible defaultOpen={false}>
      <UnitActions units={units} users={users} />
      <details className="disclosure"><summary>Create a unit</summary><div style={{ padding: '4px 16px 16px' }}><Stack component="form" direction={{ xs: 'column', lg: 'row' }} spacing={2} onSubmit={event => {
        const data = fields(event);
        change.mutate(() => write('/org-units', 'POST', { kind: unitKind, code: formText(data, 'code'), name: formText(data, 'name'), parent_id: formText(data, 'parent_id') || null }));
      }}>
        <TextField select label="Unit type" value={unitKind} onChange={event => setUnitKind(event.target.value)} sx={{ minWidth: 150 }}>
          <MenuItem value="department">Department</MenuItem><MenuItem value="team">Team</MenuItem><MenuItem value="designation">Designation</MenuItem>
        </TextField>
        <TextField required label="Unit code" name="code" /><TextField required label="Unit name" name="name" />
        {unitKind === 'team' && <TextField select required label="Parent department" name="parent_id" defaultValue="" sx={{ minWidth: 180 }}>
          <MenuItem value="">Select a department</MenuItem>{departments.map(unit => <MenuItem key={unit.id} value={unit.id}>{unit.name}</MenuItem>)}
        </TextField>}
        <Button type="submit" variant="contained" disabled={change.isPending}>Create unit</Button>
      </Stack></div></details>
      {!!departments.length && !!active.length && <details className="disclosure"><summary>Assign or transfer a department</summary><div style={{ padding: '4px 16px 16px' }}><Stack component="form" direction={{ xs: 'column', lg: 'row' }} spacing={2} onSubmit={event => {
        const transfer = (event.nativeEvent as SubmitEvent).submitter?.getAttribute('data-action') === 'transfer';
        const data = fields(event);
        change.mutate(() => write(transfer ? '/memberships/department-transfer' : '/memberships/department', 'POST', {
          department_id: formText(data, 'department_id'), user_id: formText(data, 'user_id'),
        }));
      }}>
        <UserSelect users={active} name="user_id" label="Person" />
        <TextField select required label="Department" name="department_id" defaultValue="" sx={{ minWidth: 190 }}>
          <MenuItem value="">Select a department</MenuItem>{departments.map(unit => <MenuItem key={unit.id} value={unit.id}>{unit.name}</MenuItem>)}
        </TextField>
        <Button type="submit" data-action="assign" disabled={change.isPending}>Assign department</Button>
        <Button type="submit" data-action="transfer" disabled={change.isPending}>Transfer department</Button>
      </Stack></div></details>}
    </Panel>
    {departments.length > 0 && active.length > 0 && <Panel title="Create a project" subtitle="Set up a new project with a responsible manager" icon={CreateNewFolderOutlinedIcon} collapsible defaultOpen={false}>
      <Stack component="form" spacing={2} onSubmit={event => {
        const data = fields(event);
        const project = Object.fromEntries(data.entries());
        if (!project.starts_on) delete project.starts_on;
        if (!project.ends_on) delete project.ends_on;
        change.mutate(() => write('/projects', 'POST', project));
      }}>
        <Stack direction={{ xs: 'column', lg: 'row' }} spacing={2}>
          <TextField required label="Project name" name="name" /><TextField required label="Project code" name="code" />
          <TextField label="Time zone" name="timezone" helperText="Leave blank to use the company default" />
        </Stack>
        <Stack direction={{ xs: 'column', lg: 'row' }} spacing={2}>
          <TextField label="Description" name="description" sx={{ flex: 1 }} />
          <TextField label="Start date" name="starts_on" type="date" slotProps={{ inputLabel: { shrink: true } }} />
          <TextField label="End date" name="ends_on" type="date" slotProps={{ inputLabel: { shrink: true } }} />
        </Stack>
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
          <TextField select required label="Department" name="department_id" defaultValue="" sx={{ minWidth: 190 }}>
            <MenuItem value="">Select a department</MenuItem>{departments.map(unit => <MenuItem key={unit.id} value={unit.id}>{unit.name}</MenuItem>)}
          </TextField>
          <UserSelect name="manager_id" label="Responsible manager" users={active} />
          <Button type="submit" variant="contained" disabled={change.isPending}>Create project</Button>
        </Stack>
      </Stack>
    </Panel>}
    {can(actor, 'rbac.manage') && <Panel title="Roles and permissions" subtitle="Create roles, edit their permissions and grant them to people" icon={AdminPanelSettingsOutlinedIcon} collapsible defaultOpen={false}>
      <Stack component="form" direction={{ xs: 'column', lg: 'row' }} spacing={2} onSubmit={event => {
        const data = fields(event);
        change.mutate(() => write('/roles', 'POST', Object.fromEntries(data.entries())));
      }}>
        <TextField required label="Role code" name="code" /><TextField required label="Role name" name="name" /><TextField required label="Reason" name="reason" />
        <Button type="submit" variant="contained" disabled={change.isPending}>Create role</Button>
      </Stack>
      <TextField select label="Role to edit" value={editRole} onChange={event => setEditRole(event.target.value)} sx={{ maxWidth: 300 }}>
        <MenuItem value="">Select a role</MenuItem>{roles.data?.map(row => <MenuItem key={row.code} value={row.code}>{row.name}</MenuItem>)}
      </TextField>
      {role && <RoleEditor key={`${role.code}:${role.version}`} role={role} />}
      {!!users.length && <Stack component="form" direction={{ xs: 'column', lg: 'row' }} spacing={2} onSubmit={event => {
        const revoke = (event.nativeEvent as SubmitEvent).submitter?.getAttribute('data-action') === 'revoke';
        const data = fields(event);
        const path = `/users/${formText(data, 'user_id')}/roles/${formText(data, 'role_code')}`;
        change.mutate(() => write(revoke ? `${path}/revoke` : path, revoke ? 'POST' : 'PUT', { reason: formText(data, 'reason') }));
      }}>
        <UserSelect users={users} name="user_id" label="Person" />
        <TextField required select label="Role" name="role_code" defaultValue="" sx={{ minWidth: 150 }}>
          <MenuItem value="">Select a role</MenuItem>{roles.data?.map(row => <MenuItem key={row.code} value={row.code}>{row.name}</MenuItem>)}
        </TextField>
        <TextField required label="Reason" name="reason" />
        <Button type="submit" data-action="grant" disabled={change.isPending}>Grant role</Button>
        <Button type="submit" data-action="revoke" disabled={change.isPending}>Revoke role</Button>
      </Stack>}
    </Panel>}
  </Stack>;
}

function RoleEditor({ role }: { role: Role }) {
  const [active, setActive] = useState(role.active);
  const change = useChange();
  return <Stack component="form" spacing={2} onSubmit={event => {
    const data = fields(event);
    const permissionCodes = formText(data, 'permission_codes').split(/[\s,]+/).filter(Boolean);
    change.mutate(() => write(`/roles/${role.code}/permissions`, 'PUT', { permission_codes: permissionCodes, reason: formText(data, 'reason'), active, version: role.version }));
  }}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <TextField label="Permission codes" name="permission_codes" defaultValue={role.permissions.join(', ')} helperText="Separate permission codes with commas." />
    <TextField required label="Reason" name="reason" /><FormControlLabel label="Active role" control={<Checkbox checked={active} disabled={role.system} onChange={event => setActive(event.target.checked)} />} />
    <Button type="submit" sx={{ alignSelf: 'flex-start' }} disabled={change.isPending}>Save permissions</Button>
  </Stack>;
}

function Handovers({ actor, project, users, units, members, manages }: { actor: Actor; project?: Project; users: User[]; units: Unit[]; members: Membership[]; manages: boolean }) {
  const records = useList<Handover>('/handovers');
  const [scope, setScope] = useState(project ? 'project' : 'department');
  const change = useChange();
  const departments = units.filter(unit => unit.kind === 'department' && unit.status === 'active');
  const names = new Map([...users.map(user => [user.userId, user.name] as const), ...members.map(member => [member.user_id, member.display_name] as const)]);

  return <Panel title="Handovers" subtitle="Give the project manager or department lead role to someone else" icon={SwapHorizRoundedIcon} badge={records.data?.length} collapsible defaultOpen={false}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    {(manages || departments.length > 0) && <Stack component="form" direction={{ xs: 'column', lg: 'row' }} spacing={2} onSubmit={event => {
      const data = fields(event);
      const form = event.currentTarget;
      change.mutate(async () => {
        await write('/handovers', 'POST', {
          incoming_id: formText(data, 'incoming_id'), reason: formText(data, 'reason'),
          ...(scope === 'department' ? { unit_id: formText(data, 'unit_id') } : { project_id: project?.id }),
        });
        form.reset();
        void records.refetch();
      });
    }}>
      {departments.length > 0 && <TextField select label="Hand over" value={scope} onChange={event => setScope(event.target.value)} sx={{ minWidth: 170 }}>
        <MenuItem value="project" disabled={!project || !manages}>{project ? project.name : 'Selected project'}</MenuItem><MenuItem value="department">A department</MenuItem>
      </TextField>}
      {scope === 'department' && <TextField select required label="Department" name="unit_id" defaultValue="" sx={{ minWidth: 180 }}>
        <MenuItem value="">Select a department</MenuItem>{departments.map(unit => <MenuItem key={unit.id} value={unit.id}>{unit.name}</MenuItem>)}
      </TextField>}
      {users.length ? <UserSelect users={users.filter(user => user.status === 'active')} name="incoming_id" label="New lead" />
        : <TextField select required label="New lead" name="incoming_id" defaultValue="" sx={{ minWidth: 190 }}>
          <MenuItem value="">Select a project member</MenuItem>{members.filter(member => member.user_id !== actor.userId).map(member => <MenuItem key={member.id} value={member.user_id}>{member.display_name}</MenuItem>)}
        </TextField>}
      <TextField required label="Reason" name="reason" />
      <Button type="submit" variant="contained" disabled={change.isPending || (scope === 'project' && !project)}>Hand over</Button>
    </Stack>}
    <Feedback error={records.error} loading={records.isPending}>
      {!records.data?.length && <EmptyState icon={SwapHorizRoundedIcon} title="No handovers yet" />}
      <div className="list">{records.data?.map(row => <div className="list-row" key={row.id}>
        <span className="row-icon"><SwapHorizRoundedIcon /></span>
        <span className="grow"><div className="title">{names.get(row.outgoing_id) || 'Previous lead'} → {names.get(row.incoming_id) || 'New lead'}</div><div className="sub">{row.reason} · {row.created_at.slice(0, 10)}</div></span>
        <Status value={row.state} />
      </div>)}</div>
    </Feedback>
  </Panel>;
}

export default function NativePeople({ actor, project, members, manages }: { actor: Actor; project?: Project; members: Membership[]; manages: boolean }) {
  const admin = actor.roles.includes('ADMIN') && can(actor, 'org.manage');
  const users = useList<User>('/users', admin);
  const units = useList<Unit>('/org-units', admin);
  const change = useChange();
  const accounts = users.data || [];
  return <Stack spacing={3}>
    {project && <Panel title={`${project.name} members`} subtitle="People who can work in this project" icon={GroupsOutlinedIcon} badge={members.length} collapsible defaultOpen={false}>
      {change.error && <Alert severity="error">{change.error.message}</Alert>}
      {!members.length && <EmptyState icon={GroupsOutlinedIcon} title="No members yet" />}
      <div className="card-grid" style={{ gridTemplateColumns: 'repeat(auto-fill,minmax(220px,1fr))', gap: 10 }}>{members.map(member => <div className="list-row" key={member.id}>
        <Avatar name={member.display_name} small /><div className="grow"><div className="title">{member.display_name}</div><div className="sub">Since {member.valid_from.slice(0, 10)}</div></div><Status value={member.role} />
      </div>)}</div>
      {manages && <Stack component="form" direction={{ xs: 'column', sm: 'row' }} spacing={1.5} onSubmit={event => {
        const data = fields(event);
        change.mutate(() => write(`/projects/${project.id}/memberships`, 'POST', { user_id: formText(data, 'user_id') }));
      }}>
        {admin ? <UserSelect name="user_id" label="Add a person" users={accounts.filter(user => user.status === 'active' && !members.some(member => member.user_id === user.userId))} />
          : <TextField required size="small" name="user_id" label="User ID" />}
        <Button type="submit" variant="contained" startIcon={<PersonAddAltOutlinedIcon />} disabled={change.isPending}>Add member</Button>
      </Stack>}
    </Panel>}
    <Handovers actor={actor} project={project} users={accounts} units={units.data || []} members={members} manages={manages} />
    {admin && <>
      <div><div className="eyebrow">Administration</div><Typography variant="body2" color="text.secondary">Organization-wide settings. Open a section to make changes.</Typography></div>
      <Feedback error={users.error || units.error} loading={users.isPending || units.isPending}>
        <AdminPeople actor={actor} users={accounts} units={units.data || []} />
        <OrgManagement units={units.data || []} users={accounts} />
      </Feedback>
    </>}
  </Stack>;
}
