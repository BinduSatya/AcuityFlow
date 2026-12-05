"""Public response shapes. Runtime rows may carry additional versioned fields."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, JsonValue, create_model


class ResponseFields(BaseModel):
    model_config = ConfigDict(extra="allow")


def view(name, /, **fields):
    """Construct a named DTO. A tuple supplies a default for an optional field."""
    return create_model(name, __base__=ResponseFields, **fields)


def row(name, /, **fields):
    return view(name, id=str, organisation_id=str, **fields)


Role = Literal["ADMIN", "MANAGER", "CONTRIBUTOR"]
Fields = dict[str, JsonValue]
Membership = view("SessionMembership", organisationId=str, membershipId=str, role=Role)
Principal = view(
    "SessionActor",
    userId=str,
    employeeId=str,
    organisationId=str,
    membershipId=str,
    role=Role,
    email=str,
    name=str,
    memberships=list[Membership],
)
Invitation = view(
    "IssuedInvitation",
    id=str,
    employeeId=str,
    email=str,
    role=Role,
    expiresAt=datetime,
    demoToken=str,
    delivery=str,
)
IssuedVerification = create_model(
    "IssuedVerification", __base__=Invitation, demoToken=(str | None, ...)
)
Accepted = view("AcceptedInvitation", employeeId=str, organisationId=str, role=Role, status=str)
Project = row(
    "ProjectRecord", name=str, provider_type=str, timezone=str, status=str, policy_version_id=str
)
ProjectSummary = view(
    "ProjectSummary",
    id=str,
    name=str,
    timezone=str,
    status=str,
    provider=str,
    projectRole=str,
)
Calendar = row(
    "WorkCalendar", name=str, timezone=str, weekday_mask=list[int], work_minutes_per_day=int
)
Employee = view("DirectoryEmployee", id=str, name=str, email=str, status=str, role=Role | None)
EmployeeSummary = create_model("EmployeeSummary", __base__=Employee, pendingInvite=bool)
Ticket = view(
    "TicketView",
    id=str,
    projectId=str,
    sprintId=str | None,
    title=str,
    description=str | None,
    status=str,
    severity=str | None,
    assigneeIds=list[str],
    version=int,
    sourceUrl=str | None,
    createdBy=str | None,
    sync=str,
)
QueuedTicket = view("QueuedTicketWrite", status=str, commandId=str, ticket=Ticket)
Comment = view(
    "TicketComment", id=str, ticketId=str, authorEmployeeId=str | None, body=str, postedAt=datetime
)
Dependency = row(
    "TicketDependency",
    from_ticket_id=str,
    to_ticket_id=str,
    relation=str,
    source=str,
    valid_from=datetime,
    valid_to=datetime | None,
)
Sprint = row(
    "SprintRecord",
    project_id=str,
    name=str,
    start_date=date,
    end_date=date,
    release_date=date | None,
    state=str,
    version=int,
    closure_version=int,
    closed_at=datetime | None,
    closed_by=str | None,
)
SprintMember = row(
    "SprintTicketMembership",
    sprint_id=str,
    project_ticket_id=str,
    added_at=datetime,
    outcome=str | None,
    current_estimate_minutes=int | None,
    remaining_minutes=int | None,
)
SprintTicket = create_model(
    "SprintTicket",
    __base__=Ticket,
    remainingMinutes=int | None,
    remainingVersion=int,
    estimateMinutes=int | None,
)
Facts = view(
    "SprintFacts",
    sprintId=str,
    state=str,
    committedTickets=int,
    doneTickets=int,
    blockedTickets=int | None,
    completionPct=float | None,
    remainingMinutes=int,
    burnedMinutes=int,
)
Point = view(
    "BurndownPoint",
    localDate=date,
    baseline=int,
    idealRemaining=float | None,
    actualRemaining=int,
    scopeAdded=int,
    scopeRemoved=int,
    closedCount=int,
    burnedMinutes=int | None,
    capacityMinutes=int | None,
    version=int,
    freshness=str,
    sourceEventIds=list[str],
)
Outcome = view(
    "ClosedTicketOutcome",
    membership_id=str,
    ticket_id=str,
    outcome=str,
    spillover_reason=str | None,
)
Snapshot = row(
    "DailySnapshot",
    sprint_id=str,
    employee_id=str | None,
    local_date=date,
    unit=str,
    baseline=int,
    remaining=int,
    closed_count=int,
    scope_added=int,
    scope_removed=int,
    burned_minutes=int | None,
    capacity_minutes=int | None,
    version=int,
    as_of=datetime,
    freshness=str,
    source_event_ids=(list[str], []),
    closure_version=(int | None, None),
    ticket_outcomes=(list[Outcome], []),
)
Capacity = view(
    "EmployeeCapacity",
    employeeId=str,
    version=int,
    grossMinutes=int,
    approvedLeaveMinutes=int,
    overheadMinutes=int,
    bandwidthPct=float,
    availableMinutes=int,
    workingDays=int,
)
Leave = row(
    "LeaveRecord",
    employee_id=str,
    start_date=date,
    end_date=date,
    partial_minutes=int | None,
    type=str,
    status=str,
    version=int,
    approver_id=str | None,
    decided_at=datetime | None,
)
Worklog = row(
    "WorklogRecord",
    ticket_id=str,
    employee_id=str,
    sprint_id=str | None,
    work_date=date,
    minutes=int,
    kind=str,
    source=str,
    note=str | None,
    version=int,
)
Integration = view(
    "ProjectIntegration",
    id=str,
    mode=str,
    projectIds=list[str],
    capabilities=dict[str, bool],
    lastSuccessAt=datetime | None,
)
SimulatedSync = view("SimulatedSync", mode=str, applied=list[str], conflicts=list[str])
GithubSync = view("GithubIssueSync", mode=str, created=int, updated=int, unchanged=int, ignored=int)
JobResult = view("LocalJobResult", id=str, status=str, deduplicated=bool, created=int)
Job = row("JobRecord", project_id=str, job_type=str, local_date=date, status=str, created_count=int)
Checkin = row(
    "CheckinRecord",
    employee_id=str,
    project_id=str,
    local_date=date,
    state=str,
    version=int,
    summary=str,
    blocker_notes=str | None,
    non_ticket_notes=str,
    tomorrow_plan=str,
)
Report = row(
    "DailyReport",
    project_id=str,
    recipient_id=str,
    role=Role,
    local_date=date,
    version=int,
    facts=Fields,
    status=str,
)
Evidence = row(
    "EvidenceRecord",
    employee_id=str,
    project_id=str | None,
    sprint_id=str | None,
    ticket_id=str | None,
    type=str,
    summary=str,
    occurred_at=datetime,
    source_version=int,
    visibility=str,
    verification_state=str,
)
Retro = row("Retrospective", sprint_id=str, employee_id=str | None, state=str, version=int)
RetroResponse = row(
    "RetroResponse",
    retro_id=str,
    question_key=str,
    response_text=str,
    visibility=str,
    version=int,
)
Action = row(
    "RetroAction",
    retro_id=str,
    owner_employee_id=str,
    title=str,
    status=str,
    due_date=date | None,
    version=(int, 1),
)
RetroDetail = view("RetroDetail", retro=Retro, responses=list[RetroResponse], actions=list[Action])
Notification = row(
    "InboxNotification", recipient_id=str, content_ref=str, state=str, created_at=datetime
)
Citation = view("SourceCitation", type=str, id=str)
Conversation = row(
    "ChatConversation", employee_id=str, project_id=str, created_at=datetime, mode=str
)
Proposal = row(
    "ActionProposal",
    actor_employee_id=str,
    project_id=str,
    ticket_id=str,
    operation=str,
    expected_version=int,
    changes=Fields,
    consequence=str,
    status=str,
    expires_at=datetime,
    citations=list[Citation],
)
Template = row(
    "ReviewTemplate",
    name=str,
    version=int,
    state=str,
    owner_employee_id=str,
    target_employee_id=str | None,
    target_role=str | None,
)
Metric = row(
    "ReviewMetric",
    template_id=str,
    metric_key=str,
    title=str,
    rubric=str,
    field_type=str,
    weight=float,
    max_score=float | None,
    required=bool,
    locked=bool,
    sort_order=int,
)
TemplateDetail = view("ReviewTemplateDetail", template=Template, metrics=list[Metric])
Cycle = row(
    "ReviewCycle",
    name=str,
    state=str,
    creator_id=str,
    period_start=date,
    period_end=date,
    template_id=str,
    timezone=str,
    common_scale=float,
    consolidation_method=str,
)
Assignment = row(
    "ReviewAssignment",
    cycle_id=str,
    employee_id=str,
    reviewer_id=str,
    effective_template_id=str,
    reviewer_weight=float,
    state=str,
)
ReviewerException = row("ReviewerException", cycle_id=str, employee_id=str, state=str, reason=str)
Result = row(
    "ReviewResult",
    cycle_id=str,
    employee_id=str,
    result_version=int,
    method=str,
    final_score=float,
    approved_by=str,
    approved_at=datetime,
    published_at=datetime | None,
)
Form = row("ReviewForm", assignment_id=str, author_id=str, form_type=str, state=str, version=int)
ReviewResponse = row(
    "ReviewResponse",
    form_id=str,
    metric_id=str,
    response_text=str,
    human_score=float | None,
    rationale=str | None,
    version=int,
)
Attachment = row(
    "ReviewAttachment",
    owner_employee_id=str,
    media_type=str,
    size_bytes=int,
    filename=str,
    sha256=str,
    scan_status=str,
    created_at=datetime,
)
FormDetail = create_model(
    "ReviewFormDetail", __base__=Form, responses=list[ReviewResponse], attachments=list[Attachment]
)
Export = row(
    "ExportJob",
    actor_id=str,
    resource_type=str,
    resource_id=str,
    format=str,
    status=str,
    filename=str,
    size_bytes=int,
    expires_at=datetime,
)
Audit = row(
    "AuditEvent",
    actor_id=str,
    action=str,
    entity_type=str,
    entity_id=str,
    occurred_at=datetime,
    before=Fields | None,
    after=Fields | None,
    reason=str | None,
)
DomainError = view("DomainError", code=str, message=str)

# Keys are FastAPI route names. Identity and review endpoints reuse the same DTO wherever
# the handlers return the same projection. FastAPI generates request schemas separately.
RESPONSES = {
    "health": view("Health", status=str, provider=str, ai=str),
    "ready": view("Readiness", status=str, schemaVersion=str),
    "signup_route": view("SignupVerification", organisationId=str, verification=IssuedVerification),
    "verify_email_route": Accepted,
    "login_route": Principal,
    "password_reset_request": view(
        "LocalResetToken", status=str, delivery=str, demoToken=str | None
    ),
    "password_reset_complete": view("PasswordUpdated", status=str, sessionsRevoked=bool),
    "me": Principal,
    "organisation_switch": Principal,
    "invitation_issue": Invitation,
    "invitation_bulk_issue": list[Invitation],
    "invitation_inspect": view(
        "InvitationPreview",
        organisationName=str,
        employeeName=str,
        email=str,
        role=Role,
        expiresAt=datetime,
    ),
    "invitation_accept": Accepted,
    "invitation_revoke": view(
        "RevokedInvitation", id=str, employeeId=str, state=str, revokedAt=datetime
    ),
    "projects": list[ProjectSummary],
    "project_create": Project,
    "project_detail": Project,
    "work_calendars": list[Calendar],
    "dashboard": view(
        "ProjectDashboard",
        projectId=str,
        localDate=date,
        timezone=str,
        ticketCount=int,
        openCount=int,
        openedTodayCount=int,
        completedTodayCount=int,
        completedTodayIds=list[str],
        ageingTicketIds=list[str],
        activeSprint=Facts | None,
        tickets=list[Ticket],
    ),
    "employees": list[EmployeeSummary],
    "employee_create": Employee,
    "employee_status_change": EmployeeSummary,
    "employee_role_change": EmployeeSummary,
    "tickets": list[Ticket],
    "ticket_create": Ticket,
    "ticket_detail": Ticket,
    "ticket_patch": Ticket | QueuedTicket,
    "ticket_comments": list[Comment],
    "ticket_comment_create": create_model("CreatedComment", __base__=Comment, ticketVersion=int),
    "ticket_assignees": Ticket,
    "ticket_dependencies": list[Dependency],
    "ticket_dependency_create": create_model(
        "DependencyChange", __base__=Dependency, ticketVersion=int
    ),
    "sprints": list[Sprint],
    "sprint_create": Sprint,
    "sprint_detail": view("SprintDetail", sprint=Sprint, facts=Facts),
    "sprint_team_retro": view(
        "TeamRetrospective",
        sprintId=str,
        submittedEmployeeCount=int,
        expectedEmployeeCount=int,
        missingEmployeeCount=int,
        outcomes=view(
            "TeamSprintOutcomes",
            totalTickets=int,
            closedTickets=int,
            completionPct=float | None,
            burnedMinutes=int,
            estimatedMinutes=int | None,
            droppedOrHeldTickets=int,
            spilloverTickets=int | None,
            missingSpilloverReasons=int | None,
        ),
        actions=list[Action],
        responses=list[
            view(
                "SharedRetroResponse",
                id=str,
                retroId=str,
                employeeId=str | None,
                question=str,
                text=str,
            )
        ],
    ),
    "sprint_ticket_list": list[SprintTicket],
    "sprint_ticket_add": SprintMember,
    "sprint_ticket_remaining": SprintMember,
    "sprint_start": Sprint,
    "sprint_close": view(
        "SprintClosure", sprint=Sprint, facts=Facts, unresolvedTicketIds=list[str]
    ),
    "sprint_reopen": Sprint,
    "integrations": list[Integration],
    "github_connect": view("ConnectedRepository", connectionId=str, repositoryId=str, fullName=str),
    "github_identity": view(
        "VerifiedGithubIdentity", employeeId=str, connectionId=str, login=str, externalUserId=str
    ),
    "integration_sync": SimulatedSync | GithubSync,
    "project_sync": view("ProjectRefresh", mode=str, checked=int, updated=int),
    "github_webhook": view("WebhookReceipt", status=str),
    "snapshots": list[Snapshot],
    "snapshot_run_now": view(
        "CapturedSnapshots", sprintId=str, localDate=date, created=int, snapshots=list[Snapshot]
    ),
    "sprint_burndown": view(
        "BurndownSeries",
        sprintId=str,
        unit=str,
        numericUnit=str,
        points=list[Point],
        forecast=type(None),
        forecastReason=str,
    ),
    "capacity": list[Capacity],
    "capacity_write": create_model("SavedCapacity", __base__=Capacity, id=str),
    "leaves": list[Leave],
    "leave_create": Leave,
    "leave_decision": Leave,
    "leave_cancel": Leave,
    "leave_cancellation_decision": Leave,
    "worklogs": list[Worklog],
    "worklog_create": Worklog,
    "worklog_update": Worklog,
    "worklog_history_route": list[Worklog],
    "job_run": JobResult,
    "jobs_run_due": view(
        "DueJobs",
        executed=list[create_model("ExecutedJob", __base__=JobResult, projectId=str, type=str)],
        skipped=list[view("SkippedJob", projectId=str, reason=str)],
    ),
    "retention_run_now": view(
        "RetentionCounts",
        sessions=int,
        resetTokens=int,
        invitations=int,
        exports=int,
        filesDeleted=int,
    ),
    "job_detail": Job,
    "checkins": list[Checkin],
    "checkin_submit": Checkin,
    "reports": list[Report],
    "evidence": list[Evidence],
    "retrospectives": list[RetroDetail],
    "retrospective_create": Retro,
    "retrospective_detail": RetroDetail,
    "retrospective_response_write": view(
        "SavedRetroResponse", retroVersion=int, response=RetroResponse
    ),
    "retrospective_submit": Retro,
    "retro_actions": list[Action],
    "retro_action_update": Action,
    "retro_action_create": Action,
    "retro_action_history": list[Audit],
    "notifications": list[Notification],
    "notification_read": Notification,
    "ai_message": view(
        "AssistantAnswer", conversationId=str, answer=str, citations=list[Citation], mode=str
    ),
    "ai_conversations": list[Conversation],
    "ai_action_proposals": list[Proposal],
    "ai_action_propose": Proposal,
    "ai_action_confirm": view("ConfirmedAction", status=str, proposalId=str, ticket=Ticket),
    "ai_action_dismiss": Proposal,
    "review_cycles": list[Cycle],
    "review_cycle_create": view(
        "CreatedCycle", cycle=Cycle, assignmentCount=int, unresolvedEmployeeIds=list[str]
    ),
    "review_cycle_activate": Cycle,
    "review_templates": list[Template],
    "review_template_detail": TemplateDetail,
    "review_template_create": TemplateDetail,
    "review_exception_list": list[ReviewerException],
    "review_exception_resolve": view(
        "ResolvedException", exception=ReviewerException, assignment=Assignment
    ),
    "review_reassign": view("ReassignedReview", assignment=Assignment, previousAssignmentId=str),
    "review_assignments": list[Assignment],
    "review_results": list[Result],
    "review_assignment_detail": view(
        "ReviewAssignmentDetail",
        assignment=Assignment,
        cycle=Cycle,
        metrics=list[Metric],
        forms=list[FormDetail],
    ),
    "review_evidence": list[Evidence],
    "review_field_draft": view(
        "ReviewFieldDraft",
        draftText=str,
        suggestedScore=float | None,
        citations=list[Citation],
        mode=str,
    ),
    "review_response_write": view("SavedReviewResponse", formVersion=int, response=ReviewResponse),
    "review_form_submit": view("SubmittedReview", form=Form, score=str, coveredWeight=str),
    "review_form_return": Form,
    "review_approve": Result,
    "review_publish": Result,
    "review_correct": Result,
    "review_result_history": list[Result],
    "review_result_detail": Result,
    "export_create": Export,
    "review_cycle_export_create": Export,
    "export_detail": Export,
    "attachment_upload_route": Attachment,
    "audit_events": list[Audit],
}
RESPONSES["ticket_dependency_remove"] = RESPONSES["ticket_dependency_create"]
