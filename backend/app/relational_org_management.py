"""Organisation, project, membership, and company administration."""

from datetime import date
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, Field, model_validator

from .relational_work import Code, Name, Version, audit, required, router, row, rows, secured


class UnitEdit(BaseModel):
    version: Version
    code: Code | None = None
    name: Name | None = None
    parent_id: UUID | None = None


class ProjectEdit(BaseModel):
    version: Version
    code: Code | None = None
    name: Name | None = None
    description: str | None = Field(default=None, max_length=4000)
    starts_on: date | None = None
    ends_on: date | None = None
    department_id: UUID | None = None
    timezone: str | None = Field(default=None, max_length=80)


class Archive(BaseModel):
    version: Version
    reason: str = Field(min_length=1, max_length=2000)


class MembershipChange(BaseModel):
    user_id: UUID
    effective_at: AwareDatetime | None = None


class MembershipEnd(BaseModel):
    version: Version
    effective_at: AwareDatetime | None = None
    reason: str = Field(min_length=1, max_length=2000)


class Responsibility(BaseModel):
    user_id: UUID
    effective_at: AwareDatetime | None = None


class DesignationChange(BaseModel):
    designation_id: UUID
    effective_at: AwareDatetime | None = None


class CompanySettings(BaseModel):
    name: Name
    timezone: str = Field(max_length=80)
    working_minutes_per_day: int = Field(ge=1, le=1440)
    weekdays: set[int] = Field(min_length=1)
    effective_date: date

    @model_validator(mode="after")
    def check_weekdays(self):
        if not self.weekdays.issubset(set(range(1, 8))):
            raise ValueError("Weekdays must be 1 through 7")
        return self


def _unit(conn, actor, unit_id, *, kind=None):
    unit = required(row(conn, "SELECT * FROM people.org_units WHERE id=%s AND organisation_id=%s FOR UPDATE", (unit_id, actor.organisation_id)), "Unit")
    if kind and unit["kind"] != kind:
        raise HTTPException(422, f"Expected a {kind}")
    return unit


def _project(conn, actor, project_id):
    return required(row(conn, "SELECT * FROM people.projects WHERE id=%s AND organisation_id=%s FOR UPDATE", (project_id, actor.organisation_id)), "Project")


def _active_unit(conn, actor, unit_id, kind):
    unit = _unit(conn, actor, unit_id, kind=kind)
    if unit["status"] != "active":
        raise HTTPException(422, f"{kind.capitalize()} is archived")
    return unit


def _user(conn, actor, user_id):
    return required(row(conn, "SELECT id,designation_id FROM people.users WHERE id=%s AND organisation_id=%s AND status='active' FOR UPDATE", (user_id, actor.organisation_id)), "Active user")


def _version(record, version):
    if record["version"] != version:
        raise HTTPException(409, "Record changed; reload and retry")


def _effective(conn, supplied):
    return row(conn, "SELECT coalesce(%s,transaction_timestamp()) AS at", (supplied,))["at"]


@router.patch("/org-units/{unit_id}")
def edit_unit(unit_id: UUID, payload: UnitEdit, request: Request):
    def save(conn, actor):
        before = _unit(conn, actor, unit_id)
        _version(before, payload.version)
        if before["status"] != "active":
            raise HTTPException(409, "Archived units cannot be edited")
        changes = payload.model_dump(exclude_unset=True, exclude={"version"})
        if "parent_id" in changes:
            if before["kind"] != "team":
                raise HTTPException(422, "Only teams have a parent")
            if changes["parent_id"] is None:
                raise HTTPException(422, "A team requires a department parent")
            _active_unit(conn, actor, changes["parent_id"], "department")
        if not changes or any(value is None for key, value in changes.items() if key != "parent_id"):
            raise HTTPException(422, "Provide valid unit changes")
        result = row(conn, "UPDATE people.org_units SET code=coalesce(%s,code),name=coalesce(%s,name),parent_id=coalesce(%s,parent_id),updated_at=now(),version=version+1 WHERE id=%s RETURNING *", (changes.get("code"), changes.get("name"), changes.get("parent_id"), unit_id))
        audit(conn, actor, "org_unit", "updated", result, before)
        return result
    return secured(request, "org.manage", save, role="ADMIN", people=True)


@router.post("/org-units/{unit_id}/archive")
def archive_unit(unit_id: UUID, payload: Archive, request: Request):
    def save(conn, actor):
        before = _unit(conn, actor, unit_id)
        _version(before, payload.version)
        if before["status"] != "active":
            raise HTTPException(409, "Unit is already archived")
        if row(conn, "SELECT 1 FROM people.memberships WHERE unit_id=%s AND (valid_to IS NULL OR valid_to>transaction_timestamp()) LIMIT 1", (unit_id,)):
            raise HTTPException(409, "End active unit memberships before archiving")
        if before["kind"] == "department" and (row(conn, "SELECT 1 FROM people.org_units WHERE parent_id=%s AND status='active' LIMIT 1", (unit_id,)) or row(conn, "SELECT 1 FROM people.projects WHERE department_id=%s AND status='active' LIMIT 1", (unit_id,))):
            raise HTTPException(409, "Archive active teams and projects first")
        if before["kind"] == "designation" and row(conn, "SELECT 1 FROM people.users WHERE designation_id=%s AND status='active' LIMIT 1", (unit_id,)):
            raise HTTPException(409, "Reassign active users before archiving this designation")
        result = row(conn, "UPDATE people.org_units SET status='archived',updated_at=now(),version=version+1 WHERE id=%s RETURNING *", (unit_id,))
        audit(conn, actor, "org_unit", "archived", result, before, reason=payload.reason)
        return result
    return secured(request, "org.manage", save, role="ADMIN", people=True)


@router.patch("/projects/{project_id}")
def edit_project(project_id: UUID, payload: ProjectEdit, request: Request):
    def save(conn, actor):
        before = _project(conn, actor, project_id)
        _version(before, payload.version)
        if before["status"] != "active":
            raise HTTPException(409, "Archived projects cannot be edited")
        changes = payload.model_dump(exclude_unset=True, exclude={"version"})
        if not changes or any(changes[key] is None for key in ("code", "name", "department_id", "timezone") if key in changes):
            raise HTTPException(422, "Provide valid project changes")
        if "department_id" in changes:
            _active_unit(conn, actor, changes["department_id"], "department")
        if "timezone" in changes:
            try:
                ZoneInfo(changes["timezone"])
            except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
                raise HTTPException(422, "Invalid project timezone") from exc
        start = changes.get("starts_on", before["starts_on"])
        end = changes.get("ends_on", before["ends_on"])
        if start and end and end < start:
            raise HTTPException(422, "Project end date must follow start date")
        result = row(conn, """UPDATE people.projects SET code=coalesce(%s,code),name=coalesce(%s,name),description=%s,starts_on=%s,ends_on=%s,department_id=coalesce(%s,department_id),timezone=coalesce(%s,timezone),updated_at=now(),version=version+1 WHERE id=%s RETURNING *""", (changes.get("code"), changes.get("name"), changes.get("description", before["description"]), start, end, changes.get("department_id"), changes.get("timezone"), project_id))
        audit(conn, actor, "project", "updated", result, before)
        return result
    return secured(request, "project.manage", save, role="ADMIN", people=True)


@router.post("/projects/{project_id}/archive")
def archive_project(project_id: UUID, payload: Archive, request: Request):
    def save(conn, actor):
        before = _project(conn, actor, project_id)
        _version(before, payload.version)
        if before["status"] != "active":
            raise HTTPException(409, "Project is already archived")
        if row(conn, "SELECT 1 FROM work.sprints WHERE project_id=%s AND state IN ('planned','active') LIMIT 1", (project_id,)):
            raise HTTPException(409, "Close or cancel planned and active sprints first")
        if row(conn, "SELECT 1 FROM people.memberships WHERE project_id=%s AND valid_from>transaction_timestamp() LIMIT 1", (project_id,)):
            raise HTTPException(409, "Cancel future memberships before archiving")
        current = rows(conn, "SELECT * FROM people.memberships WHERE project_id=%s AND valid_from<=transaction_timestamp() AND (valid_to IS NULL OR valid_to>transaction_timestamp()) FOR UPDATE", (project_id,))
        for membership in current:
            ended = row(conn, "UPDATE people.memberships SET valid_to=transaction_timestamp(),end_reason='project_archived',updated_at=now(),version=version+1 WHERE id=%s RETURNING *", (membership["id"],))
            audit(conn, actor, "membership", "ended", ended, membership, reason=payload.reason)
        result = row(conn, "UPDATE people.projects SET status='archived',updated_at=now(),version=version+1 WHERE id=%s RETURNING *", (project_id,))
        audit(conn, actor, "project", "archived", result, before, reason=payload.reason)
        return result
    return secured(request, "project.manage", save, role="ADMIN", people=True)


@router.get("/org-units/{unit_id}/memberships")
def unit_memberships(unit_id: UUID, request: Request, history: bool = False):
    def load(conn, actor):
        _unit(conn, actor, unit_id)
        return rows(conn, """SELECT m.*,u.display_name FROM people.memberships m JOIN people.users u ON u.id=m.user_id WHERE m.unit_id=%s AND (%s OR tstzrange(m.valid_from,m.valid_to,'[)') @> transaction_timestamp()) ORDER BY m.valid_from DESC,m.id""", (unit_id, history))
    return secured(request, "org.manage", load, role="ADMIN")


@router.post("/teams/{team_id}/memberships", status_code=201)
def add_team_member(team_id: UUID, payload: MembershipChange, request: Request):
    def save(conn, actor):
        _active_unit(conn, actor, team_id, "team")
        _user(conn, actor, payload.user_id)
        effective = _effective(conn, payload.effective_at)
        membership = row(conn, """INSERT INTO people.memberships (organisation_id,user_id,unit_id,unit_kind,role,valid_from,actor_id) VALUES (%s,%s,%s,'team','member',%s,%s) RETURNING *""", (actor.organisation_id, payload.user_id, team_id, effective, actor.user_id))
        audit(conn, actor, "membership", "team_member_assigned", membership)
        return membership
    return secured(request, "org.manage", save, role="ADMIN", people=True)


@router.post("/memberships/{membership_id}/end")
def end_unit_membership(membership_id: UUID, payload: MembershipEnd, request: Request):
    def save(conn, actor):
        before = required(row(conn, """SELECT m.* FROM people.memberships m JOIN people.org_units u ON u.id=m.unit_id WHERE m.id=%s AND m.organisation_id=%s AND u.kind IN ('team','designation') FOR UPDATE OF m""", (membership_id, actor.organisation_id)), "Unit membership")
        _version(before, payload.version)
        effective = _effective(conn, payload.effective_at)
        if effective <= before["valid_from"] or (before["valid_to"] and effective >= before["valid_to"]):
            raise HTTPException(422, "End must fall within the membership period")
        ended = row(conn, "UPDATE people.memberships SET valid_to=%s,end_reason=%s,updated_at=now(),version=version+1 WHERE id=%s RETURNING *", (effective, payload.reason, membership_id))
        if before["unit_kind"] == "designation":
            conn.execute("UPDATE people.users SET designation_id=NULL WHERE id=%s AND designation_id=%s", (before["user_id"], before["unit_id"]))
        audit(conn, actor, "membership", "ended", ended, before, reason=payload.reason)
        return ended
    return secured(request, "org.manage", save, role="ADMIN", people=True)


@router.post("/users/{user_id}/designation", status_code=201)
def assign_designation(user_id: UUID, payload: DesignationChange, request: Request):
    def save(conn, actor):
        _user(conn, actor, user_id)
        _active_unit(conn, actor, payload.designation_id, "designation")
        effective = _effective(conn, payload.effective_at)
        if effective > row(conn, "SELECT transaction_timestamp() AS at")["at"]:
            raise HTTPException(422, "Future designation changes are not supported")
        previous = row(conn, """SELECT * FROM people.memberships WHERE user_id=%s AND unit_kind='designation' AND tstzrange(valid_from,valid_to,'[)') @> %s FOR UPDATE""", (user_id, effective))
        if previous:
            if previous["unit_id"] == payload.designation_id:
                raise HTTPException(409, "User already has this designation")
            if effective <= previous["valid_from"]:
                raise HTTPException(422, "Change must follow the previous designation start")
            ended = row(conn, "UPDATE people.memberships SET valid_to=%s,end_reason='designation_changed',updated_at=now(),version=version+1 WHERE id=%s RETURNING *", (effective, previous["id"]))
            audit(conn, actor, "membership", "designation_ended", ended, previous)
        result = row(conn, """INSERT INTO people.memberships (organisation_id,user_id,unit_id,unit_kind,role,valid_from,actor_id) VALUES (%s,%s,%s,'designation','member',%s,%s) RETURNING *""", (actor.organisation_id, user_id, payload.designation_id, effective, actor.user_id))
        conn.execute("UPDATE people.users SET designation_id=%s WHERE id=%s", (payload.designation_id, user_id))
        audit(conn, actor, "membership", "designation_assigned", result)
        return result
    return secured(request, "org.manage", save, role="ADMIN", people=True)


def _assign_responsibility(conn, actor, *, project_id=None, unit_id=None, payload):
    if project_id:
        scope = _project(conn, actor, project_id)
        if scope["status"] != "active":
            raise HTTPException(422, "Project is archived")
        department_id, role = scope["department_id"], "manager"
    else:
        _active_unit(conn, actor, unit_id, "department")
        department_id, role = unit_id, "lead"
    _user(conn, actor, payload.user_id)
    effective = _effective(conn, payload.effective_at)
    if effective < row(conn, "SELECT transaction_timestamp() AS at")["at"]:
        raise HTTPException(422, "Past responsibility changes are not supported")
    eligible = row(conn, """SELECT people.has_role(%s,'MANAGER',%s) AS manager,people.has_role(%s,'ADMIN',%s) AS admin""", (payload.user_id, effective, payload.user_id, effective))
    if not eligible["manager"] or eligible["admin"]:
        raise HTTPException(422, "Responsible person must hold Manager role without Admin")
    if not row(conn, """SELECT 1 FROM people.memberships WHERE user_id=%s AND unit_id=%s AND unit_kind='department' AND tstzrange(valid_from,valid_to,'[)') @> %s""", (payload.user_id, department_id, effective)):
        raise HTTPException(422, "Responsible person needs department membership")
    current = row(conn, """SELECT * FROM people.memberships WHERE project_id IS NOT DISTINCT FROM %s AND unit_id IS NOT DISTINCT FROM %s AND role=%s AND tstzrange(valid_from,valid_to,'[)') @> %s FOR UPDATE""", (project_id, unit_id, role, effective))
    if current:
        if current["user_id"] == payload.user_id:
            raise HTTPException(409, "Person is already responsible")
        if effective <= current["valid_from"]:
            raise HTTPException(422, "Assignment must follow the current responsibility start")
        ended = row(conn, "UPDATE people.memberships SET valid_to=%s,end_reason='reassigned',updated_at=now(),version=version+1 WHERE id=%s RETURNING *", (effective, current["id"]))
        audit(conn, actor, "membership", "responsibility_ended", ended, current)
    result = row(conn, """INSERT INTO people.memberships (organisation_id,user_id,unit_id,unit_kind,project_id,role,valid_from,actor_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""", (actor.organisation_id, payload.user_id, unit_id, "department" if unit_id else None, project_id, role, effective, actor.user_id))
    audit(conn, actor, "membership", f"{role}_assigned", result)
    return result


@router.post("/departments/{department_id}/lead", status_code=201)
def assign_department_lead(department_id: UUID, payload: Responsibility, request: Request):
    return secured(request, "org.manage", lambda conn, actor: _assign_responsibility(conn, actor, unit_id=department_id, payload=payload), role="ADMIN", people=True)


@router.post("/projects/{project_id}/manager", status_code=201)
def assign_project_manager(project_id: UUID, payload: Responsibility, request: Request):
    return secured(request, "project.manage", lambda conn, actor: _assign_responsibility(conn, actor, project_id=project_id, payload=payload), role="ADMIN", people=True)


@router.get("/projects/{project_id}/responsibility-history")
def project_responsibility_history(project_id: UUID, request: Request):
    def load(conn, actor):
        _project(conn, actor, project_id)
        return rows(conn, """SELECT m.id,m.user_id,u.display_name,m.valid_from,m.valid_to,m.actor_id,m.end_reason FROM people.memberships m JOIN people.users u ON u.id=m.user_id WHERE m.project_id=%s AND m.role='manager' ORDER BY m.valid_from DESC""", (project_id,))
    return secured(request, "project.manage", load, role="ADMIN")


@router.get("/company/settings")
def company_settings(request: Request, effective_date: date | None = None):
    def load(conn, actor):
        company = required(row(conn, "SELECT name FROM people.organisations WHERE id=%s", (actor.organisation_id,)), "Company")
        selected = row(conn, """SELECT id,revision,config FROM ops.settings WHERE kind='company' AND organisation_id=%s AND setting_key=%s AND state='active' AND (config->>'effective_date')::date<=coalesce(%s,(transaction_timestamp() AT TIME ZONE coalesce((SELECT config->>'timezone' FROM ops.settings WHERE kind='company' AND organisation_id=%s ORDER BY revision DESC LIMIT 1),'Asia/Kolkata'))::date) ORDER BY (config->>'effective_date')::date DESC,revision DESC LIMIT 1""", (actor.organisation_id, f"defaults:{actor.organisation_id}", effective_date, actor.organisation_id))
        return selected or {"revision": 0, "config": {"name": company["name"], "timezone": "Asia/Kolkata", "working_minutes_per_day": 480, "weekdays": [1, 2, 3, 4, 5], "effective_date": None}}
    return secured(request, "org.manage", load, role="ADMIN")


@router.put("/company/settings")
def update_company_settings(payload: CompanySettings, request: Request):
    def save(conn, actor):
        try:
            ZoneInfo(payload.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise HTTPException(422, "Invalid company timezone") from exc
        today = row(conn, "SELECT (transaction_timestamp() AT TIME ZONE %s)::date AS day", (payload.timezone,))["day"]
        if payload.effective_date < today:
            raise HTTPException(422, "Company settings cannot be backdated")
        key = f"defaults:{actor.organisation_id}"
        latest = row(conn, """SELECT coalesce(max(revision),0) AS revision FROM ops.settings WHERE kind='company' AND organisation_id=%s AND setting_key=%s""", (actor.organisation_id, key))
        config = payload.model_dump(mode="json")
        config["weekdays"] = sorted(payload.weekdays)
        result = row(conn, """INSERT INTO ops.settings (kind,setting_key,revision,state,config,owner_id,organisation_id) VALUES ('company',%s,%s,'active',%s,%s,%s) RETURNING *""", (key, latest["revision"] + 1, Jsonb(config), actor.user_id, actor.organisation_id))
        if payload.effective_date <= today:
            conn.execute("UPDATE people.organisations SET name=%s WHERE id=%s", (payload.name, actor.organisation_id))
        audit(conn, actor, "company_setting", "revised", result)
        return result
    return secured(request, "org.manage", save, role="ADMIN", people=True)
