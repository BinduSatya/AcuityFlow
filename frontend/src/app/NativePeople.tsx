import { Alert, Button, Checkbox, FormControlLabel, InputAdornment, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { write } from '../api/client';
import { type Actor, type Membership, type Project, type Unit, type User, Avatar, can, EmptyState, Feedback, Panel, Status, useChange, useList, useRecord } from './native';
import AccountTreeOutlinedIcon from '@mui/icons-material/AccountTreeOutlined';
import AdminPanelSettingsOutlinedIcon from '@mui/icons-material/AdminPanelSettingsOutlined';
import BadgeOutlinedIcon from '@mui/icons-material/BadgeOutlined';
import CreateNewFolderOutlinedIcon from '@mui/icons-material/CreateNewFolderOutlined';
import GroupsOutlinedIcon from '@mui/icons-material/GroupsOutlined';
import PersonAddAltOutlinedIcon from '@mui/icons-material/PersonAddAltOutlined';
import SearchRoundedIcon from '@mui/icons-material/SearchRounded';
import SwapHorizRoundedIcon from '@mui/icons-material/SwapHorizRounded';

type CredentialDelivery = 'LOCAL_ONLY' | 'EMAIL_SENT' | 'EMAIL_FAILED';

type Role = { code: string; name: string; system: boolean; active: boolean; permissions: string[]; version: number };
type Handover = {
  id: string; project_id: string | null; unit_id: string | null; incoming_id: string;
  outgoing_id: string; requested_by: string; state: string; version: number; is_emergency: boolean; reason: string;
  requirements?: { submission_id: string; submitted_at: string | null }[];
};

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
  const departments = units.filter(unit => unit.kind === 'department');
  const role = roles.data?.find(row => row.code === editRole);
  const [accountId, setAccountId] = useState('');
  const [query, setQuery] = useState('');
  const account = users.find(user => user.userId === accountId);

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
      <div className="list" style={{ maxHeight: 420, overflowY: 'auto' }}>{users.filter(user => `${user.name} ${user.employeeNo} ${user.email || ''}`.toLowerCase().includes(query.toLowerCase())).map(user => <div className="list-row" key={user.userId}>
        <Avatar name={user.name} small /><div className="grow"><div className="title">{user.name}</div><div className="sub">{user.employeeNo}{user.email && ` · ${user.email}`}</div></div><Status value={user.status} />
      </div>)}</div>
      {!!users.length && <details className="disclosure"><summary>Account actions — reset password or disable an account</summary><div style={{ padding: '4px 16px 16px' }}><Stack component="form" direction={{ xs: 'column', lg: 'row' }} spacing={2} alignItems={{ lg: 'center' }} onSubmit={event => {
        const submitter = (event.nativeEvent as SubmitEvent).submitter;
        const data = fields(event);
        if (!account) return;
        const action = submitter?.getAttribute('data-action');
        clearCredential();
        change.mutate(async () => {
          const reason = formText(data, 'reason');
          if (action === 'reset') {
            const result = await write<{ resetToken: string; delivery: CredentialDelivery }>(`/users/${account.userId}/reset-token`, 'POST', { reason });
            setCredential({ token: result.resetToken, delivery: result.delivery });
          } else {
            await write(`/users/${account.userId}/status`, 'PATCH', {
              status: account.status === 'inactive' ? 'active' : 'inactive', version: account.version, reason,
            });
          }
        });
      }}>
        <TextField select required label="Account" value={accountId} onChange={event => setAccountId(event.target.value)} sx={{ minWidth: 190 }}>
          <MenuItem value="">Select a person</MenuItem>{users.map(user => <MenuItem key={user.userId} value={user.userId}>{user.name}</MenuItem>)}
        </TextField>
        <TextField label="Reason" name="reason" required />
        {account?.status === 'active' && <Button type="submit" data-action="reset" disabled={change.isPending}>Issue reset token</Button>}
        {account && ['active', 'inactive'].includes(account.status) && account.userId !== actor.userId && <Button type="submit" data-action="status" color={account.status === 'inactive' ? 'primary' : 'warning'} disabled={change.isPending}>{account.status === 'inactive' ? 'Reactivate account' : 'Disable account'}</Button>}
      </Stack></div></details>}
    </Panel>
    <Panel title="Organizational units" subtitle="Departments, teams and designations" icon={AccountTreeOutlinedIcon} badge={units.length} collapsible defaultOpen={false}>
      <div className="list">{units.map(unit => <div className="list-row" key={unit.id}><span className="row-icon"><AccountTreeOutlinedIcon /></span><div className="grow"><div className="title">{unit.name}</div><div className="sub">{unit.code}</div></div><Status value={unit.kind} /></div>)}</div>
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
        change.mutate(() => write('/projects', 'POST', Object.fromEntries(data.entries())));
      }}>
        <Stack direction={{ xs: 'column', lg: 'row' }} spacing={2}>
          <TextField required label="Project name" name="name" /><TextField required label="Project code" name="code" />
          <TextField required label="Time zone" name="timezone" defaultValue={Intl.DateTimeFormat().resolvedOptions().timeZone} />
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

function HandoverDetails({ handover, actor, onUpdated }: { handover: Handover; actor: Actor; onUpdated: () => void }) {
  const path = `/handovers/${handover.id}`;
  const detail = useRecord<Handover>(path);
  const change = useChange();
  const row = detail.data || handover;
  const pending = row.state === 'pending' || row.state === 'requested';
  return <Stack spacing={1}>
    <Feedback error={detail.error} loading={detail.isPending}>
      {change.error && <Alert severity="error">{change.error.message}</Alert>}
      <Typography>{row.reason}</Typography>
      {row.requirements?.map(requirement => <Typography key={requirement.submission_id} variant="body2">Review feedback · {requirement.submitted_at ? 'Submitted' : 'Pending'}</Typography>)}
      {pending && <Stack direction="row" spacing={1}>
        {row.incoming_id === actor.userId && <Button disabled={change.isPending} onClick={() => change.mutate(async () => { await write(`${path}/accept`, 'POST', { version: row.version }); onUpdated(); })}>Accept handover</Button>}
        {(row.requested_by === actor.userId || row.outgoing_id === actor.userId || actor.roles.includes('ADMIN')) && <Button disabled={change.isPending} onClick={() => change.mutate(async () => { await write(`${path}/cancel`, 'POST', { version: row.version }); onUpdated(); })}>Cancel handover</Button>}
      </Stack>}
    </Feedback>
  </Stack>;
}

function Handovers({ actor, project, users, units, members, manages }: { actor: Actor; project?: Project; users: User[]; units: Unit[]; members: Membership[]; manages: boolean }) {
  const records = useList<Handover>('/handovers');
  const [opened, setOpened] = useState('');
  const [scope, setScope] = useState('project');
  const [emergency, setEmergency] = useState(false);
  const change = useChange();
  const chosen = records.data?.find(row => row.id === opened);

  return <Panel title="Handovers" subtitle="Hand a project or department over to a new lead" icon={SwapHorizRoundedIcon} badge={records.data?.length} collapsible defaultOpen={!!records.data?.some(row => ['pending','requested'].includes(row.state))}>
    {change.error && <Alert severity="error">{change.error.message}</Alert>}
    <Feedback error={records.error} loading={records.isPending}>
      {!records.data?.length && <EmptyState icon={SwapHorizRoundedIcon} title="No handovers yet" />}
      <div className="list">{records.data?.map(row => <button type="button" className={`list-row${row.id === opened ? ' selected' : ''}`} key={row.id} onClick={() => setOpened(row.id)} aria-pressed={row.id === opened}>
        <span className="row-icon"><SwapHorizRoundedIcon /></span><span className="grow"><div className="title">{row.reason}</div><div className="sub">{row.is_emergency ? 'Emergency handover' : 'Handover'}</div></span><Status value={row.state} />
      </button>)}</div>
      {chosen && <HandoverDetails key={chosen.id} handover={chosen} actor={actor} onUpdated={() => { void records.refetch(); }} />}
    </Feedback>
    {(manages || (can(actor, 'org.manage') && units.length > 0)) && <details className="disclosure"><summary>Start a handover</summary><div style={{ padding: '4px 16px 16px' }}><Stack component="form" spacing={2} onSubmit={event => {
      const data = fields(event);
      change.mutate(() => write(emergency ? '/handovers/emergency' : '/handovers', 'POST', {
        incoming_id: formText(data, 'incoming_id'), reason: formText(data, 'reason'),
        ...(scope === 'department' ? { unit_id: formText(data, 'unit_id') } : { project_id: project?.id }),
      }));
    }}>
      <Stack direction={{ xs: 'column', lg: 'row' }} spacing={2}>
        <TextField select label="Scope" value={scope} onChange={event => setScope(event.target.value)} sx={{ minWidth: 150 }}>
          <MenuItem value="project" disabled={!project}>Selected project</MenuItem>{units.some(unit => unit.kind === 'department') && <MenuItem value="department">Department</MenuItem>}
        </TextField>
        {scope === 'department' && <TextField select required label="Department" name="unit_id" defaultValue="" sx={{ minWidth: 180 }}>
          <MenuItem value="">Select a department</MenuItem>{units.filter(unit => unit.kind === 'department').map(unit => <MenuItem key={unit.id} value={unit.id}>{unit.name}</MenuItem>)}
        </TextField>}
        {users.length ? <UserSelect users={users.filter(user => user.status === 'active')} name="incoming_id" label="Incoming lead" />
          : <TextField select required label="Incoming lead" name="incoming_id" defaultValue="" sx={{ minWidth: 190 }}>
            <MenuItem value="">Select a project member</MenuItem>{members.filter(member => member.user_id !== actor.userId).map(member => <MenuItem key={member.id} value={member.user_id}>{member.display_name}</MenuItem>)}
          </TextField>}
        <TextField required label="Reason" name="reason" />
      </Stack>
      {can(actor, 'handover.emergency') && <FormControlLabel label="Emergency handover" control={<Checkbox checked={emergency} onChange={event => setEmergency(event.target.checked)} />} />}
      <Button type="submit" variant="contained" sx={{ alignSelf: 'flex-start' }} disabled={change.isPending || (scope === 'project' && !project)}>{emergency ? 'Complete emergency handover' : 'Request handover'}</Button>
    </Stack></div></details>}
  </Panel>;
}

export default function NativePeople({ actor, project, members, manages }: { actor: Actor; project?: Project; members: Membership[]; manages: boolean }) {
  const admin = actor.roles.includes('ADMIN') && can(actor, 'org.manage');
  const users = useList<User>('/users', admin);
  const units = useList<Unit>('/org-units', admin);
  const change = useChange();
  const accounts = users.data || [];
  return <Stack spacing={3}>
    {project && <Panel title={`${project.name} members`} subtitle="People who can work in this project" icon={GroupsOutlinedIcon} badge={members.length}>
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
      </Feedback>
    </>}
  </Stack>;
}
