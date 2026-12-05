import asyncio
import hashlib
import hmac
import json
from contextlib import asynccontextmanager, nullcontext
from datetime import UTC, date, datetime
from decimal import Decimal
from threading import Lock
from time import monotonic
from typing import Literal
from urllib.parse import urlencode
from uuid import uuid4

from fastapi import (
    BackgroundTasks,
    Cookie,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Request,
    Response,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .ai_actions_service import (
    confirm_proposal,
    dismiss_proposal,
    list_proposals,
    propose_ticket_status,
)
from .analytics import project_dashboard
from .api_contract import install_api_contract
from .assistant_service import ask
from .attachments_service import MAX_BYTES, MIME_EXTENSIONS
from .attachments_service import download as attachment_download
from .attachments_service import upload as attachment_upload
from .audit_service import append_audit
from .config import Settings
from .delivery import (
    active_worklogs,
    calculate_capacity,
    can_decide_leave,
    create_leave,
    create_worklog,
    decide_leave,
    decide_leave_cancellation,
    request_leave_cancellation,
    set_sprint_capacity,
    update_worklog,
    worklog_history,
)
from .evidence_service import list_evidence
from .exports_service import MIME, create_export, export_details, get_export
from .github_app_service import (
    app_configured,
    find_installation_id,
    installation_token,
    list_org_repositories,
)
from .github_auth_service import (
    FLOW_COOKIE,
    FLOW_SECONDS,
    begin_flow,
    exchange_user,
    link_user,
    linked_user_id,
    read_flow,
)
from .github_service import (
    connect_repository,
    create_issue,
    ingest_webhook,
    sync_repository,
    update_issue,
    verify_identity,
)
from .github_user_service import (
    accessible_repositories,
    github_request,
    repository_action,
    save_credentials,
    user_token,
    validate_encryption_key,
)
from .identity_mail import deliver_credential
from .identity_service import (
    accept_invitation,
    change_employee_status,
    change_membership_role,
    complete_password_reset,
    create_employee,
    inspect_invitation,
    issue_bulk_invitations,
    issue_invitation,
    request_password_reset,
    revoke_invitation,
    signup_organisation,
    verify_signup,
)
from .jobs_service import run_job, submit_checkin
from .legacy_daily_delivery import deliver_daily_emails
from .mail import mail_enabled
from .object_storage import build_s3_storage, stored_file_response
from .projects_service import create_manual_project
from .retention_service import run_retention
from .retro_service import (
    action_history,
    create_action,
    create_retro,
    retro_view,
    save_retro_response,
    submit_retro,
    team_retro_view,
    update_action,
)
from .review_cycles_service import (
    activate_cycle,
    create_cycle,
    list_reviewer_exceptions,
    reassign_reviewer,
    resolve_reviewer_exception,
    visible_templates,
)
from .review_templates_service import create_template
from .reviews_service import (
    approve_result,
    correct_result,
    evidence_for_assignment,
    field_draft,
    publish_result,
    return_form,
    review_detail,
    save_response,
    submit_form,
    visible_assignments,
)
from .scheduler_service import run_due
from .security import token_digest
from .services import (
    active_project_grant,
    actor_from_session,
    find,
    login,
    login_user,
    project_ticket,
    refresh_simulated_project,
    require_project,
    revoke_user_tokens,
    switch_organisation,
    sync_simulated,
    ticket_view,
    update_ticket,
)
from .session_token import read_session
from .sprint_service import (
    add_ticket,
    close_sprint,
    create_sprint,
    list_sprint_tickets,
    reopen_sprint,
    sprint_facts,
    start_sprint,
    update_remaining_effort,
)
from .sprint_snapshots_service import burndown_series, capture_snapshot
from .store import JsonStore, Store, open_store
from .store_s3 import S3JsonStore
from .ticket_ops import (
    add_comment,
    add_dependency,
    assign_ticket,
    list_comments,
    list_dependencies,
    remove_dependency,
)
from .worker import run_scheduler


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str
    password: str


class SignupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=320)
    organisation_name: str = Field(min_length=1, max_length=160)


class SignupVerify(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=32, max_length=200)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)


class InvitationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    employee_id: str
    role: str


class BulkInvitationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invitations: list[InvitationIssue] = Field(min_length=1, max_length=100)


class EmployeeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=320)


class EmployeeStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ACTIVE", "INACTIVE"]
    reason: str = Field(min_length=1, max_length=400)


class EmployeeRoleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["ADMIN", "MANAGER", "CONTRIBUTOR"]
    reason: str = Field(min_length=1, max_length=400)


class InvitationRevoke(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=400)


class InvitationAccept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str
    password: str = Field(min_length=12, max_length=128)


class PasswordResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=320)


class PasswordResetComplete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=32, max_length=200)
    password: str = Field(min_length=12, max_length=128)


class OrganisationSwitch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    organisation_id: str


class TicketPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=10000)
    status: str | None = None
    blocker_reason: str | None = Field(default=None, max_length=2000)


class TicketCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    severity: str = "MEDIUM"
    connection_id: str | None = None


class ManualProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=150)
    timezone: str = "Asia/Kolkata"
    calendar_id: str
    manager_ids: list[str] = Field(max_length=50)
    member_ids: list[str] = Field(max_length=500)
    primary_manager_id: str | None = None
    worklog_required: bool = True


class GithubConnect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str
    owner: str = Field(min_length=1, max_length=100)
    repo: str = Field(min_length=1, max_length=100)
    enable_writes: bool = False


class GithubIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    login: str = Field(min_length=1, max_length=100)
    proof_token: SecretStr = Field(min_length=1, max_length=1024)


class GithubIssueCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(default="", max_length=10000)


class GithubIssueUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["open", "closed"]


class GithubPullCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(default="", max_length=10000)
    head: str = Field(min_length=1, max_length=250)
    base: str = Field(min_length=1, max_length=250)
    draft: bool = False


class GithubPullUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["open", "closed"]


class GithubReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event: Literal["APPROVE", "REQUEST_CHANGES", "COMMENT"]
    body: str = Field(default="", max_length=10000)


class TicketCommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=5000)


class TicketAssignmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    employee_ids: list[str] = Field(max_length=50)


class TicketDependencyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    blocked_by_id: str


class TicketDependencyRemove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


class LeaveCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_date: date
    end_date: date
    partial_minutes: int | None = None
    type: str = "PLANNED"


class LeaveDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str
    version: int = Field(ge=1)


class LeaveCancellationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


class LeaveCancellationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    approve: bool


class WorklogCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str
    work_date: date
    minutes: int = Field(gt=0, le=1440)
    note: str = Field(default="", max_length=2000)
    kind: Literal["WORK", "PR"] = "WORK"


class WorklogUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    work_date: date | None = None
    minutes: int | None = Field(default=None, gt=0, le=1440)
    note: str | None = Field(default=None, max_length=2000)
    kind: Literal["WORK", "PR"] | None = None


class SprintCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str
    name: str = Field(min_length=1, max_length=120)
    start_date: date
    end_date: date
    release_date: date


class SprintTicketAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str
    estimate_minutes: int = Field(ge=0, le=100000)


class RemainingEffortUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    remaining_minutes: int = Field(ge=0, le=1000000)


class SprintClose(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exception_reason: str | None = Field(default=None, min_length=5, max_length=2000)


class SprintReopen(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    reason: str = Field(min_length=5, max_length=2000)


class SprintCapacityWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    employee_id: str
    bandwidth_pct: int = Field(ge=0, le=100)
    version: int | None = Field(default=None, ge=1)


class JobRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str
    job_type: str
    local_date: date


class CheckinSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    summary: str = Field(min_length=1, max_length=10000)
    non_ticket_notes: str = Field(default="", max_length=5000)
    tomorrow_plan: str = Field(default="", max_length=5000)
    blocker_notes: str | None = Field(default=None, max_length=5000)


class AssistantQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None


class AssistantTicketStatusProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket_id: str
    version: int = Field(ge=1)
    status: Literal["TODO", "IN_PROGRESS", "BLOCKED", "DONE", "HOLD"]
    blocker_reason: str | None = Field(default=None, max_length=2000)


class ReviewResponseWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    response_text: str = Field(default="", max_length=10000)
    human_score: Decimal | None = None
    rationale: str = Field(default="", max_length=5000)
    evidence_ids: list[str] | None = Field(default=None, max_length=50)


class ReviewSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


class ReviewReturn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=5, max_length=5000)


class ReviewApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    final_score: Decimal
    rationale: str = Field(min_length=1, max_length=5000)


class ReviewCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    final_score: Decimal
    reason: str = Field(min_length=5, max_length=5000)


class ReviewCycleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=150)
    template_id: str
    employee_ids: list[str] = Field(min_length=1, max_length=200)
    period_start: date
    period_end: date
    submission_start: date
    submission_deadline: date
    reviewer_deadline: date
    approval_deadline: date
    timezone: str = "Asia/Kolkata"


class ReviewerReassignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewer_id: str
    reason: str = Field(min_length=5, max_length=2000)


class ReviewerExceptionResolution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewer_id: str
    project_ids: list[str] = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=5, max_length=2000)


class ReviewMetricCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric_key: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    rubric: str = Field(min_length=1, max_length=4000)
    field_type: Literal["RATING", "TEXT"]
    max_score: int | None = Field(default=None, ge=1, le=100)
    weight: int = Field(ge=0, le=100)
    required: bool = True
    locked: bool = False
    sort_order: int = Field(ge=0)


class ReviewTemplateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=150)
    target_role: Literal["CONTRIBUTOR", "MANAGER", "ADMIN"]
    target_employee_id: str | None = None
    parent_template_id: str | None = None
    metrics: list[ReviewMetricCreate] = Field(min_length=1, max_length=50)


class ExportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_id: str
    format: str


class CycleExportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["pdf", "docx", "xlsx"]


class RetroCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sprint_id: str


class RetroResponseWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    response_text: str = Field(max_length=10000)
    visibility: str = "MANAGER_SHARED"


class RetroSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


class RetroActionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["TODO", "IN_PROGRESS", "DONE"]
    version: int | None = Field(default=None, ge=1)


class RetroActionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    retro_id: str
    title: str = Field(min_length=1, max_length=500)
    owner_employee_id: str
    due_date: date


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()

    business_now = config.business_now

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config.validate_deployment()
        app.state.object_storage = build_s3_storage(config)
        if config.legacy_api_enabled:
            if config.s3_state_bucket:
                store_context = nullcontext(
                    S3JsonStore(
                        config.absolute(config.seed_file),
                        config.s3_state_bucket,
                        config.s3_state_key,
                        config.s3_region,
                        config.demo_password,
                        profile=config.s3_profile,
                    )
                )
            else:
                store_context = open_store(config)
        else:
            from .postgres_store import PostgresStore

            store_context = PostgresStore(config.database_url)
        with store_context as db:
            app.state.store = db
            stopped = asyncio.Event()
            scheduled_task = None
            if config.scheduler_enabled:
                scheduled_task = asyncio.create_task(
                    run_scheduler(db, config, stopped, object_storage=app.state.object_storage)
                )
            try:
                yield
            finally:
                stopped.set()
                if scheduled_task:
                    await scheduled_task

    # Vercel's OpenTelemetry logger can be incompatible with FastAPI's native
    # telemetry. Disable these optional hooks before they intercept requests.
    app = FastAPI(
        title="AcuityFlow API",
        version="0.1.0",
        lifespan=lifespan,
        telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False},
    )
    app.state.settings = config
    from .google_chat import chat_router

    app.include_router(chat_router(config))
    if config.database_url:
        from . import (  # noqa: F401
            relational_org_management,
            relational_sprint_operations,
            relational_team_operations,
            sprint_progress,
            sprint_sheet,
        )
        from .canonical_github_sync import router as canonical_github_sync_router
        from .relational_chat import native_chat_router
        from .relational_files import router as native_files_router
        from .relational_github import native_github_router
        from .relational_github_outbound import native_github_outbound_router
        from .relational_github_poll import native_github_poll_router
        from .relational_github_user import native_github_user_router
        from .relational_handover_routes import native_handover_router
        from .relational_identity_routes import native_identity_router
        from .relational_notifications import router as native_notifications_router
        from .relational_reporting import router as native_reporting_router
        from .relational_review_support import router as review_support_router
        from .relational_review_workspace import router as review_workspace_router
        from .relational_reviews import router as native_review_router
        from .relational_work import router as native_work_router

        app.include_router(native_identity_router(config))
        app.include_router(native_chat_router(config))
        app.include_router(native_handover_router())
        app.include_router(native_work_router)
        app.include_router(native_review_router)
        app.include_router(review_support_router)
        app.include_router(review_workspace_router)
        app.include_router(native_files_router)
        app.include_router(native_github_router(config))
        app.include_router(native_github_poll_router(config))
        app.include_router(native_github_outbound_router(config))
        app.include_router(native_github_user_router(config))
        app.include_router(canonical_github_sync_router(config))
        app.include_router(native_notifications_router)
        app.include_router(native_reporting_router)
    failed_logins: dict[tuple[str, str], list[float]] = {}
    reset_requests: dict[tuple[str, str], list[float]] = {}
    signup_requests: dict[str, list[float]] = {}
    login_lock = Lock()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key"],
    )

    @app.exception_handler(HTTPException)
    async def domain_error(request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": f"HTTP_{exc.status_code}", "message": str(exc.detail)},
        )

    def store(request: Request) -> Store:
        return request.app.state.store

    def actor(request: Request, af_session: str | None = Cookie(default=None)) -> dict:
        return actor_from_session(store(request), af_session, config.session_signing_secret)

    @app.middleware("http")
    async def protect_writes(request: Request, call_next):
        if request.method in {"POST", "PATCH", "PUT", "DELETE"}:
            origin = request.headers.get("origin")
            if origin and origin not in config.allowed_origins:
                return JSONResponse(
                    status_code=403, content={"code": "HTTP_403", "message": "Origin rejected"}
                )
            if (
                request.url.path.startswith("/api/v1/")
                and request.url.path != "/api/v1/auth/login"
                and request.cookies.get("af_session")
            ):
                csrf = request.headers.get("x-csrf-token", "")
                cookie_csrf = request.cookies.get("af_csrf", "")
                if not csrf or not hmac.compare_digest(csrf, cookie_csrf):
                    return JSONResponse(
                        status_code=403, content={"code": "HTTP_403", "message": "CSRF rejected"}
                    )
                try:
                    claims = read_session(
                        request.cookies["af_session"], config.session_signing_secret
                    )
                except HTTPException:
                    return JSONResponse(
                        status_code=401, content={"code": "HTTP_401", "message": "Session expired"}
                    )
                if not hmac.compare_digest(claims["csrfDigest"], token_digest(csrf)):
                    return JSONResponse(
                        status_code=403, content={"code": "HTTP_403", "message": "CSRF rejected"}
                    )
        return await call_next(request)

    @app.get("/health")
    def health():
        return {"status": "ok", "provider": "simulated", "ai": "deterministic"}

    @app.get("/ready")
    def ready(db: Store = Depends(store)):
        if config.legacy_api_enabled:
            return {"status": "ready", "schemaVersion": db.snapshot()["metadata"]["schema_version"]}
        with db.pool.connection() as conn:
            conn.execute("SELECT 1 FROM people.roles LIMIT 1")
        return {"status": "ready", "schemaVersion": "relational"}

    def send_verification(issued: dict) -> None:
        delivery = deliver_credential(
            config, recipient=issued["email"], token=issued["demoToken"], kind="verify"
        )
        if delivery != "EMAIL_SENT":
            raise HTTPException(503, "Verification email could not be sent. Try again shortly.")
        issued.update(delivery=delivery, demoToken=None)

    @app.post("/api/v1/auth/signup", status_code=201)
    def signup_route(
        payload: SignupIn, request: Request, response: Response, db: Store = Depends(store)
    ):
        host = request.client.host if request.client else "local"
        current = monotonic()
        with login_lock:
            recent = [
                attempt for attempt in signup_requests.get(host, []) if current - attempt < 3600
            ]
            if len(recent) >= 3:
                raise HTTPException(429, "Too many signup requests; retry later")
            signup_requests[host] = [*recent, current]
        response.headers["Cache-Control"] = "no-store"
        return signup_organisation(
            db,
            payload.name,
            payload.email,
            payload.organisation_name,
            deliver_verification=send_verification if mail_enabled(config) else None,
        )

    @app.post("/api/v1/auth/verify-email")
    def verify_email_route(payload: SignupVerify, db: Store = Depends(store)):
        return verify_signup(db, payload.token, payload.email, payload.password)

    @app.get("/api/v1/auth/github/start", status_code=307, response_class=RedirectResponse)
    def github_auth_start(request: Request, intent: str = "login", db: JsonStore = Depends(store)):
        if not config.github_token_encryption_key:
            raise HTTPException(503, "GitHub credential encryption is not configured")
        validate_encryption_key(config.github_token_encryption_key)
        session = request.cookies.get("af_session")
        if intent == "link":
            actor_from_session(db, session, config.session_signing_secret)
        url, flow_cookie = begin_flow(
            config.github_client_id,
            config.github_client_secret,
            config.github_callback_url,
            intent,
            session,
        )
        response = RedirectResponse(url)
        response.set_cookie(
            FLOW_COOKIE,
            flow_cookie,
            httponly=True,
            secure=config.frontend_origin.startswith("https://"),
            samesite="lax",
            max_age=FLOW_SECONDS,
            path="/api/v1/auth/github",
        )
        return response

    @app.get("/api/v1/auth/github/callback", status_code=307, response_class=RedirectResponse)
    def github_auth_callback(
        request: Request,
        code: str | None = None,
        state: str | None = None,
        error: str | None = None,
        db: JsonStore = Depends(store),
    ):
        session_token = None
        csrf_token = None
        try:
            flow = read_flow(request.cookies.get(FLOW_COOKIE), state, config.github_client_secret)
            if error or not code:
                raise HTTPException(400, "GitHub authorization was cancelled")
            credentials = exchange_user(
                code,
                flow["verifier"],
                config.github_client_id,
                config.github_client_secret,
                config.github_callback_url,
            )
            github_id, github_login = credentials["id"], credentials["login"]
            if flow["intent"] == "link":
                current_session = request.cookies.get("af_session")
                if not current_session or not hmac.compare_digest(
                    token_digest(current_session), flow["session_digest"] or ""
                ):
                    raise HTTPException(401, "AcuityFlow session changed; sign in and try again")
                principal = actor_from_session(db, current_session, config.session_signing_secret)
                link_user(db, principal["userId"], github_id, github_login)
                save_credentials(
                    db, principal["userId"], credentials, config.github_token_encryption_key
                )
                result = "linked"
            else:
                user_id = linked_user_id(db, github_id)
                save_credentials(db, user_id, credentials, config.github_token_encryption_key)
                session_token, csrf_token, _ = login_user(
                    db, user_id, config.session_ttl_minutes, config.session_signing_secret
                )
                result = "signed_in"
            response = RedirectResponse(
                f"{config.frontend_origin}/?{urlencode({'github_auth': result})}"
            )
            if session_token and csrf_token:
                secure = config.frontend_origin.startswith("https://")
                response.set_cookie(
                    "af_session",
                    session_token,
                    httponly=True,
                    samesite="lax",
                    secure=secure,
                    max_age=config.session_ttl_minutes * 60,
                )
                response.set_cookie(
                    "af_csrf",
                    csrf_token,
                    samesite="lax",
                    secure=secure,
                    max_age=config.session_ttl_minutes * 60,
                )
        except HTTPException as exc:
            response = RedirectResponse(
                f"{config.frontend_origin}/?{urlencode({'github_auth': 'error', 'message': str(exc.detail)})}"
            )
        response.delete_cookie(FLOW_COOKIE, path="/api/v1/auth/github")
        return response

    @app.post("/api/v1/auth/login")
    def login_route(
        payload: LoginIn, response: Response, request: Request, db: Store = Depends(store)
    ):
        key = (request.client.host if request.client else "local", payload.email.strip().casefold())
        current = monotonic()
        with login_lock:
            recent = [attempt for attempt in failed_logins.get(key, []) if current - attempt < 900]
            failed_logins[key] = recent
            if len(recent) >= 5:
                raise HTTPException(429, "Too many login attempts; retry later")
        try:
            session, csrf, principal = login(
                db,
                payload.email,
                payload.password,
                config.session_ttl_minutes,
                config.session_signing_secret,
            )
        except HTTPException:
            with login_lock:
                failed_logins.setdefault(key, []).append(monotonic())
            raise
        with login_lock:
            failed_logins.pop(key, None)
        secure = config.cookie_secure or config.frontend_origin.startswith("https://")
        response.set_cookie(
            "af_session",
            session,
            httponly=True,
            samesite="lax",
            secure=secure,
            max_age=config.session_ttl_minutes * 60,
        )
        response.set_cookie(
            "af_csrf",
            csrf,
            httponly=False,
            samesite="lax",
            secure=secure,
            max_age=config.session_ttl_minutes * 60,
        )
        return principal

    @app.post("/api/v1/auth/password-reset/request")
    def password_reset_request(
        payload: PasswordResetRequest,
        request: Request,
        response: Response,
        background: BackgroundTasks,
        db: Store = Depends(store),
    ):
        key = (request.client.host if request.client else "local", payload.email.strip().casefold())
        current = monotonic()
        with login_lock:
            recent = [attempt for attempt in reset_requests.get(key, []) if current - attempt < 900]
            if len(recent) >= 3:
                raise HTTPException(429, "Too many reset requests; retry later")
            reset_requests[key] = [*recent, current]
        response.headers["Cache-Control"] = "no-store"
        issued = request_password_reset(db, payload.email)
        if mail_enabled(config):
            if issued["demoToken"]:
                background.add_task(
                    deliver_credential,
                    config,
                    recipient=key[1],
                    token=issued["demoToken"],
                    kind="legacy-reset",
                )
            issued.update(delivery="EMAIL_REQUEST_ACCEPTED", demoToken=None)
        return issued

    @app.post("/api/v1/auth/password-reset/complete")
    def password_reset_complete(payload: PasswordResetComplete, db: Store = Depends(store)):
        return complete_password_reset(db, payload.token, payload.password)

    @app.get("/api/v1/auth/me")
    @app.get("/api/v1/me")
    def me(principal: dict = Depends(actor)):
        return principal

    @app.post("/api/v1/invitations", status_code=201)
    def invitation_issue(
        payload: InvitationIssue,
        response: Response,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        response.headers["Cache-Control"] = "no-store"
        issued = issue_invitation(db, principal, payload.employee_id, payload.role)
        issued["delivery"] = deliver_credential(
            config, recipient=issued["email"], token=issued["demoToken"], kind="legacy-invite"
        )
        return issued

    @app.post("/api/v1/invitations/bulk", status_code=201)
    def invitation_bulk_issue(
        payload: BulkInvitationIssue,
        response: Response,
        background: BackgroundTasks,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        response.headers["Cache-Control"] = "no-store"
        issued = issue_bulk_invitations(
            db, principal, [entry.model_dump() for entry in payload.invitations]
        )
        if mail_enabled(config):
            for invitation in issued:
                background.add_task(
                    deliver_credential,
                    config,
                    recipient=invitation["email"],
                    token=invitation["demoToken"],
                    kind="legacy-invite",
                )
                invitation["delivery"] = "EMAIL_REQUEST_ACCEPTED"
        return issued

    @app.post("/api/v1/invitations/{invitation_id}/revoke")
    def invitation_revoke(
        invitation_id: str,
        payload: InvitationRevoke,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return revoke_invitation(db, principal, invitation_id, payload.reason)

    @app.get("/api/v1/invitations/{invite_token}")
    def invitation_inspect(invite_token: str, db: Store = Depends(store)):
        return inspect_invitation(db, invite_token)

    @app.post("/api/v1/invitations/{invite_token}/accept")
    def invitation_accept(invite_token: str, payload: InvitationAccept, db: Store = Depends(store)):
        return accept_invitation(db, invite_token, payload.email, payload.password)

    @app.post("/api/v1/auth/logout", status_code=204)
    def logout(
        response: Response,
        request: Request,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        revoke_user_tokens(db, principal["userId"])
        response.delete_cookie("af_session")
        response.delete_cookie("af_csrf")

    @app.post("/api/v1/auth/switch-organisation")
    def organisation_switch(
        payload: OrganisationSwitch,
        response: Response,
        request: Request,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        session, csrf, switched = switch_organisation(
            db,
            principal,
            request.cookies["af_session"],
            payload.organisation_id,
            config.session_ttl_minutes,
            config.session_signing_secret,
        )
        secure = config.frontend_origin.startswith("https://")
        response.set_cookie(
            "af_session",
            session,
            httponly=True,
            samesite="lax",
            secure=secure,
            max_age=config.session_ttl_minutes * 60,
        )
        response.set_cookie(
            "af_csrf",
            csrf,
            httponly=False,
            samesite="lax",
            secure=secure,
            max_age=config.session_ttl_minutes * 60,
        )
        return switched

    @app.get("/api/v1/projects")
    def projects(principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        result = []
        for project in tables["projects"]:
            try:
                require_project(tables, principal, project["id"])
            except HTTPException:
                continue
            live_github = any(
                connection["provider"] == "github" and connection["status"] == "ACTIVE"
                for link in tables["project_connections"]
                if link["project_id"] == project["id"]
                for connection in tables["integration_connections"]
                if connection["id"] == link["connection_id"]
            )
            result.append(
                {
                    "id": project["id"],
                    "name": project["name"],
                    "timezone": project["timezone"],
                    "providerType": project["provider_type"].upper(),
                    "provider": "GITHUB"
                    if live_github
                    else "SIMULATED"
                    if project.get("connection_id") or project["provider_type"] == "github"
                    else "MANUAL",
                    "status": project["status"],
                    "projectRole": "MANAGER"
                    if principal["role"] == "ADMIN"
                    or any(
                        membership["project_id"] == project["id"]
                        and membership["employee_id"] == principal["employeeId"]
                        and membership["project_role"] == "MANAGER"
                        and active_project_grant(membership)
                        for membership in tables["project_memberships"]
                    )
                    else "CONTRIBUTOR",
                }
            )
        return result

    @app.get("/api/v1/work-calendars")
    def work_calendars(principal: dict = Depends(actor), db: Store = Depends(store)):
        if principal["role"] != "ADMIN":
            raise HTTPException(403, "Admin calendar access required")
        return [
            row
            for row in db.snapshot()["tables"]["work_calendars"]
            if row["organisation_id"] == principal["organisationId"]
        ]

    @app.post("/api/v1/projects", status_code=201)
    def project_create(
        payload: ManualProjectCreate,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return create_manual_project(
            db, principal, **payload.model_dump(), business_now=business_now()
        )

    @app.get("/api/v1/projects/{project_id}")
    def project_detail(
        project_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        tables = db.snapshot()["tables"]
        return require_project(tables, principal, project_id)

    @app.get("/api/v1/dashboard")
    def dashboard(project_id: str, principal: dict = Depends(actor), db: Store = Depends(store)):
        return project_dashboard(db.snapshot()["tables"], principal, project_id, business_now())

    @app.get("/api/v1/employees")
    def employees(principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        if principal["role"] == "ADMIN":
            visible = {
                e["id"]
                for e in tables["employees"]
                if e["organisation_id"] == principal["organisationId"]
            }
        else:
            projects = {
                m["project_id"]
                for m in tables["project_memberships"]
                if m["employee_id"] == principal["employeeId"] and active_project_grant(m)
            }
            visible = {
                m["employee_id"]
                for m in tables["project_memberships"]
                if m["project_id"] in projects and active_project_grant(m)
            }
            visible.add(principal["employeeId"])
        return [
            {
                "id": e["id"],
                "name": e["display_name"],
                "email": e["corporate_email"],
                "status": e["status"],
                "pendingInvite": any(
                    invitation["employee_id"] == e["id"]
                    and invitation["organisation_id"] == principal["organisationId"]
                    and invitation["state"] == "ISSUED"
                    and not invitation.get("revoked_at")
                    and not invitation.get("accepted_at")
                    for invitation in tables["invitations"]
                ),
                "role": next(
                    (
                        membership["role"]
                        for membership in tables["memberships"]
                        if membership["employee_id"] == e["id"]
                        and membership["organisation_id"] == principal["organisationId"]
                        and membership["status"] == "ACTIVE"
                    ),
                    None,
                ),
            }
            for e in tables["employees"]
            if e["id"] in visible
        ]

    @app.post("/api/v1/employees", status_code=201)
    def employee_create(
        payload: EmployeeCreate, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return create_employee(db, principal, payload.name, payload.email)

    @app.patch("/api/v1/employees/{employee_id}/status")
    def employee_status_change(
        employee_id: str,
        payload: EmployeeStatusChange,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return change_employee_status(db, principal, employee_id, payload.status, payload.reason)

    @app.patch("/api/v1/employees/{employee_id}/role")
    def employee_role_change(
        employee_id: str,
        payload: EmployeeRoleChange,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return change_membership_role(db, principal, employee_id, payload.role, payload.reason)

    @app.get("/api/v1/tickets")
    def tickets(
        project_id: str | None = None,
        sprint_id: str | None = None,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        tables = db.snapshot()["tables"]
        result = []
        for join in tables["project_tickets"]:
            if project_id and join["project_id"] != project_id:
                continue
            try:
                require_project(tables, principal, join["project_id"])
            except HTTPException:
                continue
            if sprint_id and not any(
                s["project_ticket_id"] == join["id"] and s["sprint_id"] == sprint_id
                for s in tables["sprint_tickets"]
            ):
                continue
            ticket = find(tables["tickets"], join["ticket_id"])
            result.append(ticket_view(tables, ticket, join))
        return result

    @app.get("/api/v1/tickets/{ticket_id}")
    def ticket_detail(ticket_id: str, principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        ticket, join = project_ticket(tables, principal, ticket_id)
        return ticket_view(tables, ticket, join)

    @app.patch("/api/v1/tickets/{ticket_id}")
    def ticket_patch(
        ticket_id: str,
        payload: TicketPatch,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        values = payload.model_dump(exclude_unset=True, exclude={"version"})
        if "status" in values:
            values["canonical_status"] = values.pop("status")
        return update_ticket(
            db,
            principal,
            ticket_id,
            payload.version,
            values,
            business_now(),
            github_write=lambda tables, actor, ticket, join, changes: update_issue(
                tables,
                actor,
                ticket,
                join,
                changes,
                connection_token(actor, db, ticket.get("connection_id")),
            ),
        )

    @app.get("/api/v1/tickets/{ticket_id}/comments")
    def ticket_comments(
        ticket_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return list_comments(db, principal, ticket_id)

    @app.post("/api/v1/tickets/{ticket_id}/comments", status_code=201)
    def ticket_comment_create(
        ticket_id: str,
        payload: TicketCommentCreate,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return add_comment(db, principal, ticket_id, payload.body, business_now())

    @app.put("/api/v1/tickets/{ticket_id}/assignees")
    def ticket_assignees(
        ticket_id: str,
        payload: TicketAssignmentUpdate,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return assign_ticket(
            db, principal, ticket_id, payload.version, payload.employee_ids, business_now()
        )

    @app.get("/api/v1/tickets/{ticket_id}/dependencies")
    def ticket_dependencies(
        ticket_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return list_dependencies(db, principal, ticket_id)

    @app.post("/api/v1/tickets/{ticket_id}/dependencies", status_code=201)
    def ticket_dependency_create(
        ticket_id: str,
        payload: TicketDependencyCreate,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return add_dependency(
            db, principal, ticket_id, payload.blocked_by_id, payload.version, business_now()
        )

    @app.delete("/api/v1/tickets/{ticket_id}/dependencies/{dependency_id}")
    def ticket_dependency_remove(
        ticket_id: str,
        dependency_id: str,
        payload: TicketDependencyRemove,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return remove_dependency(
            db, principal, ticket_id, dependency_id, payload.version, business_now()
        )

    @app.post("/api/v1/tickets", status_code=201)
    def ticket_create(
        payload: TicketCreate,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
        idempotency_key: str | None = Header(
            default=None, alias="Idempotency-Key", min_length=1, max_length=128
        ),
    ):
        project = require_project(db.snapshot()["tables"], principal, payload.project_id)
        if project["provider_type"] == "github":
            if "severity" in payload.model_fields_set:
                raise HTTPException(422, "GitHub issues do not support a severity field")
            connection_id = payload.connection_id
            if connection_id is None:
                links = [
                    row
                    for row in db.snapshot()["tables"]["project_connections"]
                    if row["project_id"] == payload.project_id
                ]
                if len(links) == 1:
                    connection_id = links[0]["connection_id"]
            return create_issue(
                db,
                principal,
                payload.project_id,
                connection_id,
                payload.title,
                payload.description,
                idempotency_key,
                connection_token(principal, db, connection_id),
            )
        if payload.connection_id is not None:
            raise HTTPException(422, "Manual tickets do not accept a provider connection")
        with db.transaction() as tables:
            require_project(tables, principal, payload.project_id)
            if "severity" in payload.model_fields_set:
                require_project(tables, principal, payload.project_id, manage=True)
            project = find(tables["projects"], payload.project_id)
            if project["provider_type"] != "manual":
                raise HTTPException(409, "Remote ticket creation is not enabled")
            ticket_id, join_id = str(uuid4()), str(uuid4())
            ticket = {
                "id": ticket_id,
                "organisation_id": principal["organisationId"],
                "connection_id": None,
                "repository_id": None,
                "external_id": None,
                "external_key": None,
                "title": payload.title,
                "description": payload.description,
                "canonical_status": "TODO",
                "raw_status": None,
                "severity": payload.severity,
                "category": None,
                "due_at": None,
                "source_url": None,
                "created_at": business_now().isoformat(),
                "created_by": principal["employeeId"],
                "source_updated_at": None,
                "version": 1,
                "extra": {},
                "blocker_reason": None,
            }
            join = {
                "id": join_id,
                "organisation_id": principal["organisationId"],
                "project_id": payload.project_id,
                "ticket_id": ticket_id,
                "provider_item_id": None,
            }
            tables["tickets"].append(ticket)
            tables["project_tickets"].append(join)
            event_id = str(uuid4())
            created_at = business_now()
            tables["ticket_events"].append(
                {
                    "id": event_id,
                    "organisation_id": principal["organisationId"],
                    "ticket_id": ticket_id,
                    "project_ticket_id": join_id,
                    "event_type": "TICKET_CREATED",
                    "actor_employee_id": principal["employeeId"],
                    "before": None,
                    "after": {
                        "title": ticket["title"],
                        "status": ticket["canonical_status"],
                        "severity": ticket["severity"],
                    },
                    "occurred_at": created_at.isoformat(),
                    "ingested_at": created_at.isoformat(),
                }
            )
            if principal["role"] == "CONTRIBUTOR":
                tables["ticket_assignments"].append(
                    {
                        "id": str(uuid4()),
                        "organisation_id": principal["organisationId"],
                        "project_ticket_id": join_id,
                        "employee_id": principal["employeeId"],
                        "assigned_by_employee_id": principal["employeeId"],
                        "assigned_at": ticket["created_at"],
                        "ended_at": None,
                        "source_event_id": event_id,
                    }
                )
            append_audit(
                tables,
                principal["organisationId"],
                principal["employeeId"],
                "TICKET_CREATED",
                "ticket",
                ticket_id,
                after={"project_id": payload.project_id, "version": 1},
                occurred_at=created_at,
            )
            return ticket_view(tables, ticket, join)

    @app.get("/api/v1/sprints")
    def sprints(principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        result = []
        for sprint in tables["sprints"]:
            try:
                require_project(tables, principal, sprint["project_id"])
                result.append(sprint)
            except HTTPException:
                pass
        return result

    @app.post("/api/v1/sprints", status_code=201)
    def sprint_create(
        payload: SprintCreate, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return create_sprint(
            db,
            principal,
            payload.project_id,
            payload.name,
            payload.start_date,
            payload.end_date,
            payload.release_date,
        )

    @app.get("/api/v1/sprints/{sprint_id}")
    def sprint_detail(sprint_id: str, principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        sprint = find(tables["sprints"], sprint_id)
        if not sprint or sprint["organisation_id"] != principal["organisationId"]:
            raise HTTPException(404, "Sprint not found")
        require_project(tables, principal, sprint["project_id"])
        return {"sprint": sprint, "facts": sprint_facts(tables, sprint)}

    @app.get("/api/v1/sprints/{sprint_id}/team-retro")
    def sprint_team_retro(
        sprint_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return team_retro_view(db.snapshot()["tables"], principal, sprint_id)

    @app.get("/api/v1/sprints/{sprint_id}/tickets")
    def sprint_ticket_list(
        sprint_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return list_sprint_tickets(db, principal, sprint_id)

    @app.post("/api/v1/sprints/{sprint_id}/tickets", status_code=201)
    def sprint_ticket_add(
        sprint_id: str,
        payload: SprintTicketAdd,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return add_ticket(
            db, principal, sprint_id, payload.ticket_id, payload.estimate_minutes, business_now()
        )

    @app.put("/api/v1/sprints/{sprint_id}/tickets/{ticket_id}/remaining")
    def sprint_ticket_remaining(
        sprint_id: str,
        ticket_id: str,
        payload: RemainingEffortUpdate,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return update_remaining_effort(
            db,
            principal,
            sprint_id,
            ticket_id,
            payload.version,
            payload.remaining_minutes,
            business_now(),
        )

    @app.post("/api/v1/sprints/{sprint_id}/start")
    def sprint_start(sprint_id: str, principal: dict = Depends(actor), db: Store = Depends(store)):
        return start_sprint(db, principal, sprint_id, business_now())

    @app.post("/api/v1/sprints/{sprint_id}/close")
    def sprint_close(
        sprint_id: str,
        payload: SprintClose,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return close_sprint(db, principal, sprint_id, business_now(), payload.exception_reason)

    @app.post("/api/v1/sprints/{sprint_id}/reopen")
    def sprint_reopen(
        sprint_id: str,
        payload: SprintReopen,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return reopen_sprint(
            db, principal, sprint_id, payload.version, payload.reason, business_now()
        )

    @app.get("/api/v1/integrations")
    def integrations(principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        result = []
        for connection in tables["integration_connections"]:
            if connection["organisation_id"] != principal["organisationId"]:
                continue
            project_ids = [
                pc["project_id"]
                for pc in tables["project_connections"]
                if pc["connection_id"] == connection["id"]
            ]
            visible = []
            for project_id in project_ids:
                try:
                    require_project(tables, principal, project_id)
                    visible.append(project_id)
                except HTTPException:
                    pass
            if visible:
                result.append(
                    {
                        "id": connection["id"],
                        "mode": "SIMULATED"
                        if connection["status"] == "SIMULATED"
                        else (
                            "GITHUB"
                            if connection["capabilities"].get("write_tickets")
                            else "GITHUB_READ_ONLY"
                        ),
                        "projectIds": visible,
                        "capabilities": connection["capabilities"],
                        "lastSuccessAt": connection.get("last_success_at"),
                    }
                )
        return result

    def delegated_token(principal: dict, db: JsonStore) -> str:
        if app_configured(config):
            return installation_token(config)
        return user_token(
            db,
            principal,
            config.github_token_encryption_key,
            config.github_client_id,
            config.github_client_secret,
        )

    def connection_token(principal: dict, db: JsonStore, connection_id: str | None) -> str:
        connection = find(db.snapshot()["tables"]["integration_connections"], connection_id)
        if app_configured(config):
            inst_id = connection.get("installation_id") if connection else None
            return installation_token(config, installation_id=inst_id)
        if connection and connection.get("auth_mode") == "USER":
            return delegated_token(principal, db)
        return config.github_token

    def available_repositories(principal: dict, db: JsonStore) -> list[dict]:
        if app_configured(config):
            return list_org_repositories(config)
        return accessible_repositories(delegated_token(principal, db))

    def repo_action(
        principal: dict,
        db: JsonStore,
        repository_id: int,
        method: str,
        kind: str,
        number: int | None = None,
        body: dict | None = None,
    ):
        if app_configured(config):
            repo = next(
                (r for r in list_org_repositories(config) if r["id"] == repository_id),
                None,
            )
            if not repo:
                raise HTTPException(403, "GitHub repository is unavailable")
            token = installation_token(config, installation_id=repo.get("installationId"))
            return repository_action(
                token, repository_id, method, kind, number=number, body=body, repo=repo
            )
        return repository_action(
            delegated_token(principal, db), repository_id, method, kind, number=number, body=body
        )

    @app.get("/api/v1/github/status", response_model=dict)
    def github_status(principal: dict = Depends(actor), db: JsonStore = Depends(store)):
        if app_configured(config):
            return {
                "linked": True,
                "authorized": True,
                "mode": "organization",
                "login": config.github_org or "organization",
            }
        user = find(db.snapshot()["tables"]["users"], principal["userId"])
        return {
            "linked": bool(user and user.get("github_user_id")),
            "authorized": bool(user and user.get("github_credentials")),
            "login": user.get("github_login") if user else None,
        }

    @app.delete("/api/v1/github/authorization", response_model=dict)
    def github_disconnect(principal: dict = Depends(actor), db: JsonStore = Depends(store)):
        with db.transaction() as tables:
            find(tables["users"], principal["userId"]).pop("github_credentials", None)
        return {"status": "DISCONNECTED"}

    @app.get("/api/v1/github/repositories", response_model=list[dict])
    def github_repositories(principal: dict = Depends(actor), db: JsonStore = Depends(store)):
        return available_repositories(principal, db)

    @app.get("/api/v1/github/repositories/{repository_id}/issues", response_model=list[dict])
    def github_issues(
        repository_id: int, principal: dict = Depends(actor), db: JsonStore = Depends(store)
    ):
        return repo_action(principal, db, repository_id, "GET", "issues")

    @app.post(
        "/api/v1/github/repositories/{repository_id}/issues", status_code=201, response_model=dict
    )
    def github_issue_create(
        repository_id: int,
        payload: GithubIssueCreate,
        principal: dict = Depends(actor),
        db: JsonStore = Depends(store),
    ):
        return repo_action(
            principal,
            db,
            repository_id,
            "POST",
            "issues",
            body=payload.model_dump(),
        )

    @app.patch("/api/v1/github/repositories/{repository_id}/issues/{number}", response_model=dict)
    def github_issue_update(
        repository_id: int,
        number: int,
        payload: GithubIssueUpdate,
        principal: dict = Depends(actor),
        db: JsonStore = Depends(store),
    ):
        return repo_action(
            principal,
            db,
            repository_id,
            "PATCH",
            "issues",
            number=number,
            body=payload.model_dump(),
        )

    @app.get(
        "/api/v1/github/repositories/{repository_id}/issues/{number}/comments",
        response_model=list[dict],
    )
    def github_comments(
        repository_id: int,
        number: int,
        principal: dict = Depends(actor),
        db: JsonStore = Depends(store),
    ):
        repo = next(
            (r for r in available_repositories(principal, db) if r["id"] == repository_id),
            None,
        )
        if not repo:
            raise HTTPException(403, "GitHub repository is unavailable")
        return github_request(
            delegated_token(principal, db),
            "GET",
            f"/repos/{repo['fullName']}/issues/{number}/comments",
            params={"per_page": 100},
        )

    @app.post(
        "/api/v1/github/repositories/{repository_id}/issues/{number}/comments",
        status_code=201,
        response_model=dict,
    )
    def github_comment_create(
        repository_id: int,
        number: int,
        payload: TicketCommentCreate,
        principal: dict = Depends(actor),
        db: JsonStore = Depends(store),
    ):
        repo = next(
            (r for r in available_repositories(principal, db) if r["id"] == repository_id), None
        )
        if not repo:
            raise HTTPException(403, "GitHub repository is unavailable")
        return github_request(
            delegated_token(principal, db),
            "POST",
            f"/repos/{repo['fullName']}/issues/{number}/comments",
            body=payload.model_dump(),
        )

    @app.get("/api/v1/github/repositories/{repository_id}/pulls", response_model=list[dict])
    def github_pulls(
        repository_id: int, principal: dict = Depends(actor), db: JsonStore = Depends(store)
    ):
        return repo_action(principal, db, repository_id, "GET", "pulls")

    @app.post(
        "/api/v1/github/repositories/{repository_id}/pulls", status_code=201, response_model=dict
    )
    def github_pull_create(
        repository_id: int,
        payload: GithubPullCreate,
        principal: dict = Depends(actor),
        db: JsonStore = Depends(store),
    ):
        return repo_action(
            principal,
            db,
            repository_id,
            "POST",
            "pulls",
            body=payload.model_dump(),
        )

    @app.patch("/api/v1/github/repositories/{repository_id}/pulls/{number}", response_model=dict)
    def github_pull_update(
        repository_id: int,
        number: int,
        payload: GithubPullUpdate,
        principal: dict = Depends(actor),
        db: JsonStore = Depends(store),
    ):
        return repo_action(
            principal,
            db,
            repository_id,
            "PATCH",
            "pulls",
            number=number,
            body=payload.model_dump(),
        )

    @app.post(
        "/api/v1/github/repositories/{repository_id}/pulls/{number}/reviews",
        status_code=201,
        response_model=dict,
    )
    def github_review_create(
        repository_id: int,
        number: int,
        payload: GithubReviewCreate,
        principal: dict = Depends(actor),
        db: JsonStore = Depends(store),
    ):
        repo = next(
            (r for r in available_repositories(principal, db) if r["id"] == repository_id), None
        )
        if not repo:
            raise HTTPException(403, "GitHub repository is unavailable")
        return github_request(
            delegated_token(principal, db),
            "POST",
            f"/repos/{repo['fullName']}/pulls/{number}/reviews",
            body=payload.model_dump(),
        )

    @app.post("/api/v1/integrations/github", status_code=201)
    def github_connect(
        payload: GithubConnect, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        if app_configured(config):
            inst_id = find_installation_id(config, owner=payload.owner)
            selected_repo = next(
                (
                    row
                    for row in list_org_repositories(config, installation_id=inst_id)
                    if row["fullName"].casefold() == f"{payload.owner}/{payload.repo}".casefold()
                ),
                None,
            )
            if not selected_repo:
                raise HTTPException(403, "Install the GitHub App on this repository first")
            token = installation_token(config, installation_id=selected_repo["installationId"])
            return connect_repository(
                db,
                principal,
                payload.project_id,
                payload.owner,
                payload.repo,
                token,
                enable_writes=payload.enable_writes,
                auth_mode="APP",
                installation_id=selected_repo["installationId"],
            )
        user = find(db.snapshot()["tables"]["users"], principal["userId"])
        user_mode = bool(user and user.get("github_credentials"))
        token = delegated_token(principal, db) if user_mode else config.github_token
        installation_id = None
        if user_mode:
            selected_repo = next(
                (
                    row
                    for row in accessible_repositories(token)
                    if row["fullName"].casefold() == f"{payload.owner}/{payload.repo}".casefold()
                ),
                None,
            )
            if not selected_repo:
                raise HTTPException(403, "Install the GitHub App on this repository first")
            installation_id = selected_repo["installationId"]
        return connect_repository(
            db,
            principal,
            payload.project_id,
            payload.owner,
            payload.repo,
            token,
            enable_writes=payload.enable_writes,
            auth_mode="USER" if user_mode else "SHARED_TOKEN",
            installation_id=installation_id,
        )

    @app.put("/api/v1/integrations/{connection_id}/identities/{employee_id}")
    def github_identity(
        connection_id: str,
        employee_id: str,
        payload: GithubIdentity,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return verify_identity(
            db,
            principal,
            connection_id,
            employee_id,
            payload.login,
            payload.proof_token.get_secret_value(),
        )

    @app.post("/api/v1/integrations/{connection_id}/sync")
    def integration_sync(
        connection_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        connection = find(db.snapshot()["tables"]["integration_connections"], connection_id)
        if connection and connection["status"] == "ACTIVE" and connection["provider"] == "github":
            return sync_repository(
                db,
                principal,
                connection_id,
                connection_token(principal, db, connection_id),
                object_storage=app.state.object_storage,
            )
        return sync_simulated(db, principal, connection_id, business_now())

    @app.post("/api/v1/projects/{project_id}/sync")
    def project_sync(project_id: str, principal: dict = Depends(actor), db: Store = Depends(store)):
        return refresh_simulated_project(db, principal, project_id, business_now())

    @app.post("/api/v1/integrations/{connection_id}/webhook")
    async def github_webhook(connection_id: str, request: Request, db: Store = Depends(store)):
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > 1024 * 1024:
                raise HTTPException(413, "Webhook payload too large")
        raw = bytes(content)
        try:
            payload = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            raise HTTPException(422, "Invalid webhook JSON") from exc
        if not isinstance(payload, dict):
            raise HTTPException(422, "Invalid webhook payload")
        return await asyncio.to_thread(
            ingest_webhook,
            db,
            connection_id,
            config.github_webhook_secret,
            request.headers.get("x-github-delivery", ""),
            request.headers.get("x-hub-signature-256", ""),
            request.headers.get("x-github-event", ""),
            raw,
            payload,
            object_storage=app.state.object_storage,
        )

    @app.post("/api/v1/github/webhook", response_model=dict)
    async def github_app_webhook(request: Request, db: JsonStore = Depends(store)):
        raw = await request.body()
        if len(raw) > 1024 * 1024:
            raise HTTPException(413, "Webhook payload too large")
        if not config.github_webhook_secret:
            raise HTTPException(503, "GitHub webhook secret is not configured")
        signature = request.headers.get("x-hub-signature-256", "")
        expected = (
            "sha256="
            + hmac.new(config.github_webhook_secret.encode(), raw, hashlib.sha256).hexdigest()
        )
        if not hmac.compare_digest(signature, expected):
            raise HTTPException(401, "Invalid GitHub webhook signature")
        try:
            payload = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            raise HTTPException(422, "Invalid webhook JSON") from exc
        if not isinstance(payload, dict):
            raise HTTPException(422, "Invalid webhook payload")
        repo_id = str((payload.get("repository") or {}).get("id") or "")
        installation_id = (payload.get("installation") or {}).get("id")
        if not repo_id:
            return {"status": "IGNORED"}
        tables = db.snapshot()["tables"]
        connections = [
            connection
            for connection in tables["integration_connections"]
            if connection.get("auth_mode") == "USER"
            and connection.get("installation_id") == installation_id
            and any(
                repo["connection_id"] == connection["id"] and repo["external_repo_id"] == repo_id
                for repo in tables["repositories"]
            )
        ]
        results = [
            ingest_webhook(
                db,
                connection["id"],
                config.github_webhook_secret,
                request.headers.get("x-github-delivery", ""),
                signature,
                request.headers.get("x-github-event", ""),
                raw,
                payload,
            )
            for connection in connections
        ]
        return {"status": "PROCESSED" if results else "IGNORED", "connections": len(results)}

    @app.get("/api/v1/sprints/{sprint_id}/snapshots")
    def snapshots(sprint_id: str, principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        sprint = find(tables["sprints"], sprint_id)
        if not sprint:
            raise HTTPException(404, "Sprint not found")
        require_project(tables, principal, sprint["project_id"])
        return [s for s in tables["sprint_daily_snapshots"] if s["sprint_id"] == sprint_id]

    @app.post("/api/v1/sprints/{sprint_id}/snapshots/run-now")
    def snapshot_run_now(
        sprint_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return capture_snapshot(db, principal, sprint_id, business_now())

    @app.get("/api/v1/sprints/{sprint_id}/burndown")
    def sprint_burndown(
        sprint_id: str,
        unit: Literal["TICKETS", "HOURS"] = "TICKETS",
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return burndown_series(db.snapshot()["tables"], principal, sprint_id, unit)

    @app.get("/api/v1/sprints/{sprint_id}/capacity")
    def capacity(sprint_id: str, principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        sprint = find(tables["sprints"], sprint_id)
        if not sprint:
            raise HTTPException(404, "Sprint not found")
        require_project(tables, principal, sprint["project_id"])
        rows = [row for row in tables["sprint_capacity"] if row["sprint_id"] == sprint_id]
        if principal["role"] != "ADMIN":
            try:
                require_project(tables, principal, sprint["project_id"], manage=True)
            except HTTPException:
                rows = [row for row in rows if row["employee_id"] == principal["employeeId"]]
        return [
            {
                "employeeId": row["employee_id"],
                "version": row["version"],
                **calculate_capacity(tables, row),
            }
            for row in rows
        ]

    @app.put("/api/v1/sprints/{sprint_id}/capacity")
    def capacity_write(
        sprint_id: str,
        payload: SprintCapacityWrite,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return set_sprint_capacity(
            db,
            principal,
            sprint_id,
            payload.employee_id,
            payload.bandwidth_pct,
            payload.version,
            business_now(),
        )

    @app.get("/api/v1/leaves")
    def leaves(principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        if principal["role"] == "ADMIN":
            visible = {
                e["id"]
                for e in tables["employees"]
                if e["organisation_id"] == principal["organisationId"]
            }
        elif principal["role"] == "MANAGER":
            visible = {
                row["employee_id"]
                for row in tables["leave_requests"]
                if can_decide_leave(tables, principal, row)
            }
            visible.add(principal["employeeId"])
        else:
            visible = {principal["employeeId"]}
        return [
            {
                key: value
                for key, value in row.items()
                if key != "note" or row["employee_id"] == principal["employeeId"]
            }
            | {"canDecide": can_decide_leave(tables, principal, row)}
            for row in tables["leave_requests"]
            if row["employee_id"] in visible
        ]

    @app.post("/api/v1/leaves", status_code=201)
    def leave_create(
        payload: LeaveCreate, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return create_leave(
            db,
            principal,
            payload.start_date,
            payload.end_date,
            payload.partial_minutes,
            payload.type,
        )

    @app.post("/api/v1/leaves/{leave_id}/decision")
    def leave_decision(
        leave_id: str,
        payload: LeaveDecision,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return decide_leave(db, principal, leave_id, payload.decision, payload.version)

    @app.post("/api/v1/leaves/{leave_id}/cancel")
    def leave_cancel(
        leave_id: str,
        payload: LeaveCancellationRequest,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return request_leave_cancellation(db, principal, leave_id, payload.version)

    @app.post("/api/v1/leaves/{leave_id}/cancellation-decision")
    def leave_cancellation_decision(
        leave_id: str,
        payload: LeaveCancellationDecision,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return decide_leave_cancellation(db, principal, leave_id, payload.version, payload.approve)

    @app.get("/api/v1/worklogs")
    def worklogs(
        ticket_id: str | None = None,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        tables = db.snapshot()["tables"]
        result = []
        for row in active_worklogs(tables):
            if ticket_id and row["ticket_id"] != ticket_id:
                continue
            try:
                _, join = project_ticket(tables, principal, row["ticket_id"])
                if principal["role"] != "ADMIN" and row["employee_id"] != principal["employeeId"]:
                    require_project(tables, principal, join["project_id"], manage=True)
                result.append(row)
            except HTTPException:
                pass
        return result

    @app.post("/api/v1/worklogs", status_code=201)
    def worklog_create(
        payload: WorklogCreate, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return create_worklog(
            db,
            principal,
            payload.ticket_id,
            payload.work_date,
            payload.minutes,
            payload.note,
            payload.kind,
        )

    @app.patch("/api/v1/worklogs/{worklog_id}")
    def worklog_update(
        worklog_id: str,
        payload: WorklogUpdate,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return update_worklog(
            db,
            principal,
            worklog_id,
            payload.version,
            payload.model_dump(exclude_unset=True, exclude={"version"}),
            business_now(),
        )

    @app.get("/api/v1/worklogs/{worklog_id}/history")
    def worklog_history_route(
        worklog_id: str,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return worklog_history(db, principal, worklog_id)

    @app.post("/api/v1/jobs/run-now")
    def job_run(payload: JobRunIn, principal: dict = Depends(actor), db: Store = Depends(store)):
        result = run_job(
            db,
            principal,
            payload.project_id,
            payload.job_type,
            payload.local_date,
            business_now(),
            settings=config,
        )
        deliver_daily_emails(db, config, principal["organisationId"])
        return result

    @app.post("/api/v1/jobs/run-due")
    def jobs_run_due(principal: dict = Depends(actor), db: Store = Depends(store)):
        if principal["role"] != "ADMIN":
            raise HTTPException(403, "Admin scheduler access required")
        return run_due(db, business_now(), principal["organisationId"], settings=config)

    @app.post("/api/v1/retention/run-now")
    def retention_run_now(principal: dict = Depends(actor), db: Store = Depends(store)):
        if principal["role"] != "ADMIN":
            raise HTTPException(403, "Admin retention access required")
        return run_retention(
            db,
            datetime.now(UTC),
            config.absolute(config.exports_dir),
            principal["organisationId"],
            principal["employeeId"],
            object_storage=app.state.object_storage,
        )

    @app.get("/api/v1/jobs/{job_id}")
    def job_detail(job_id: str, principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        job = find(tables["job_runs"], job_id)
        if not job or job["organisation_id"] != principal["organisationId"]:
            raise HTTPException(404, "Job not found")
        require_project(tables, principal, job["project_id"], manage=True)
        return job

    @app.get("/api/v1/checkins")
    def checkins(
        project_id: str | None = None,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        tables = db.snapshot()["tables"]
        return [
            row
            for row in tables["daily_checkins"]
            if row["organisation_id"] == principal["organisationId"]
            and row["employee_id"] == principal["employeeId"]
            and (project_id is None or row["project_id"] == project_id)
        ]

    @app.post("/api/v1/checkins/{checkin_id}/submit")
    def checkin_submit(
        checkin_id: str,
        payload: CheckinSubmit,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return submit_checkin(
            db,
            principal,
            checkin_id,
            payload.version,
            payload.summary,
            payload.non_ticket_notes,
            payload.tomorrow_plan,
            payload.blocker_notes,
            business_now(),
        )

    @app.get("/api/v1/reports")
    def reports(
        project_id: str | None = None,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        tables = db.snapshot()["tables"]
        return [
            row
            for row in tables["reports"]
            if row["organisation_id"] == principal["organisationId"]
            and row["recipient_id"] == principal["employeeId"]
            and (project_id is None or row["project_id"] == project_id)
        ]

    @app.get("/api/v1/evidence")
    def evidence(
        employee_id: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return list_evidence(
            db.snapshot()["tables"],
            principal,
            employee_id,
            start_date.isoformat() if start_date else None,
            end_date.isoformat() if end_date else None,
        )

    @app.get("/api/v1/retrospectives")
    def retrospectives(principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        result = []
        for retro in tables["retrospectives"]:
            try:
                result.append(retro_view(tables, principal, retro["id"]))
            except HTTPException:
                pass
        return result

    @app.post("/api/v1/retrospectives", status_code=201)
    def retrospective_create(
        payload: RetroCreate, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return create_retro(db, principal, payload.sprint_id)

    @app.get("/api/v1/retrospectives/{retro_id}")
    def retrospective_detail(
        retro_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return retro_view(db.snapshot()["tables"], principal, retro_id)

    @app.put("/api/v1/retrospectives/{retro_id}/responses/{question_key}")
    def retrospective_response_write(
        retro_id: str,
        question_key: str,
        payload: RetroResponseWrite,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return save_retro_response(
            db,
            principal,
            retro_id,
            payload.version,
            question_key,
            payload.response_text,
            payload.visibility,
        )

    @app.post("/api/v1/retrospectives/{retro_id}/submit")
    def retrospective_submit(
        retro_id: str,
        payload: RetroSubmit,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return submit_retro(db, principal, retro_id, payload.version, business_now())

    @app.post("/api/v1/retro-actions", status_code=201)
    def retro_action_create(
        payload: RetroActionCreate, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return create_action(db, principal, **payload.model_dump(), business_now=business_now())

    @app.get("/api/v1/retro-actions/{action_id}/history")
    def retro_action_history(
        action_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return action_history(db.snapshot()["tables"], principal, action_id)

    @app.patch("/api/v1/retro-actions/{action_id}")
    def retro_action_update(
        action_id: str,
        payload: RetroActionUpdate,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return update_action(
            db, principal, action_id, payload.status, payload.version, business_now()
        )

    @app.get("/api/v1/retro-actions")
    def retro_actions(principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        result = []
        for action in tables["retro_actions"]:
            if action["organisation_id"] != principal["organisationId"]:
                continue
            if action["owner_employee_id"] == principal["employeeId"]:
                result.append({"version": 1, **action})
                continue
            retro = find(tables["retrospectives"], action["retro_id"])
            sprint = find(tables["sprints"], retro["sprint_id"])
            try:
                require_project(tables, principal, sprint["project_id"], manage=True)
                result.append({"version": 1, **action})
            except HTTPException:
                pass
        return result

    @app.get("/api/v1/notifications")
    def notifications(principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        previews: dict[str, list[dict[str, str]]] = {}
        for attempt in tables["delivery_attempts"]:
            if (
                attempt["channel"] == "EMAIL"
                and attempt["status"] == "PREVIEW"
                and attempt["organisation_id"] == principal["organisationId"]
                and attempt["notification_id"]
            ):
                previews.setdefault(attempt["notification_id"], []).append(
                    {"subject": attempt["subject"], "text_body": attempt["text_body"]}
                )
        return [
            {**row, **({"email_previews": previews[row["id"]]} if row["id"] in previews else {})}
            for row in tables["notifications"]
            if row["organisation_id"] == principal["organisationId"]
            and row["recipient_id"] == principal["employeeId"]
        ]

    @app.post("/api/v1/notifications/{notification_id}/read")
    def notification_read(
        notification_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        with db.transaction() as tables:
            notification = find(tables["notifications"], notification_id)
            if (
                not notification
                or notification["organisation_id"] != principal["organisationId"]
                or notification["recipient_id"] != principal["employeeId"]
            ):
                raise HTTPException(404, "Notification not found")
            notification["state"] = "READ"
            return notification

    @app.post("/api/v1/ai/messages")
    def ai_message(
        payload: AssistantQuestion, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return ask(
            db,
            principal,
            payload.project_id,
            payload.question,
            business_now(),
            payload.conversation_id,
        )

    @app.get("/api/v1/ai/conversations")
    def ai_conversations(principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        return [
            row
            for row in tables["chat_conversations"]
            if row["organisation_id"] == principal["organisationId"]
            and row["employee_id"] == principal["employeeId"]
        ]

    @app.get("/api/v1/ai/actions/proposals")
    def ai_action_proposals(principal: dict = Depends(actor), db: Store = Depends(store)):
        return list_proposals(db, principal)

    @app.post("/api/v1/ai/actions/proposals", status_code=201)
    def ai_action_propose(
        payload: AssistantTicketStatusProposal,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return propose_ticket_status(
            db,
            principal,
            payload.ticket_id,
            payload.version,
            payload.status,
            payload.blocker_reason,
        )

    @app.post("/api/v1/ai/actions/proposals/{proposal_id}/confirm")
    def ai_action_confirm(
        proposal_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return confirm_proposal(db, principal, proposal_id, business_now())

    @app.post("/api/v1/ai/actions/proposals/{proposal_id}/dismiss")
    def ai_action_dismiss(
        proposal_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return dismiss_proposal(db, principal, proposal_id)

    @app.get("/api/v1/review-cycles")
    def review_cycles(principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        visible_cycle_ids = {row["cycle_id"] for row in visible_assignments(tables, principal)}
        return [
            row
            for row in tables["review_cycles"]
            if row["organisation_id"] == principal["organisationId"]
            and (principal["role"] == "ADMIN" or row["id"] in visible_cycle_ids)
        ]

    @app.get("/api/v1/review-templates")
    def review_templates(principal: dict = Depends(actor), db: Store = Depends(store)):
        return visible_templates(db.snapshot()["tables"], principal)

    @app.get("/api/v1/review-templates/{template_id}")
    def review_template_detail(
        template_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        tables = db.snapshot()["tables"]
        template = next(
            (row for row in visible_templates(tables, principal) if row["id"] == template_id), None
        )
        if not template:
            raise HTTPException(404, "Published template not found")
        return {
            "template": template,
            "metrics": [
                row for row in tables["review_metrics"] if row["template_id"] == template_id
            ],
        }

    @app.post("/api/v1/review-templates", status_code=201)
    def review_template_create(
        payload: ReviewTemplateCreate,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        values = payload.model_dump()
        return create_template(db, principal, **values, business_now=business_now())

    @app.post("/api/v1/review-cycles", status_code=201)
    def review_cycle_create(
        payload: ReviewCycleCreate, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return create_cycle(db, principal, **payload.model_dump(), business_now=business_now())

    @app.post("/api/v1/review-cycles/{cycle_id}/activate")
    def review_cycle_activate(
        cycle_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return activate_cycle(db, principal, cycle_id, business_now())

    @app.get("/api/v1/review-cycles/{cycle_id}/exceptions")
    def review_exception_list(
        cycle_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return list_reviewer_exceptions(db, principal, cycle_id)

    @app.post("/api/v1/review-cycles/{cycle_id}/exceptions/{exception_id}/resolve")
    def review_exception_resolve(
        cycle_id: str,
        exception_id: str,
        payload: ReviewerExceptionResolution,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return resolve_reviewer_exception(
            db,
            principal,
            cycle_id,
            exception_id,
            payload.reviewer_id,
            payload.project_ids,
            payload.reason,
            business_now(),
        )

    @app.post("/api/v1/reviews/{assignment_id}/reassign")
    def review_reassign(
        assignment_id: str,
        payload: ReviewerReassignment,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return reassign_reviewer(
            db, principal, assignment_id, payload.reviewer_id, payload.reason, business_now()
        )

    @app.get("/api/v1/reviews")
    def review_assignments(principal: dict = Depends(actor), db: Store = Depends(store)):
        return visible_assignments(db.snapshot()["tables"], principal)

    @app.get("/api/v1/reviews/results")
    def review_results(principal: dict = Depends(actor), db: Store = Depends(store)):
        tables = db.snapshot()["tables"]
        assignments = visible_assignments(tables, principal)
        permitted = {
            (row["cycle_id"], row["employee_id"])
            for row in assignments
            if row["state"] != "REPLACED"
        }
        latest = {}
        for row in tables["review_results"]:
            key = (row["cycle_id"], row["employee_id"])
            if key not in latest or row["result_version"] > latest[key]["result_version"]:
                latest[key] = row
        return [
            row
            for row in latest.values()
            if row["organisation_id"] == principal["organisationId"]
            and (
                principal["role"] == "ADMIN"
                or ((row["cycle_id"], row["employee_id"]) in permitted and row.get("published_at"))
            )
        ]

    @app.get("/api/v1/reviews/{assignment_id}")
    def review_assignment_detail(
        assignment_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return review_detail(db.snapshot()["tables"], principal, assignment_id)

    @app.get("/api/v1/reviews/{assignment_id}/evidence")
    def review_evidence(
        assignment_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return evidence_for_assignment(db.snapshot()["tables"], principal, assignment_id)

    @app.post("/api/v1/reviews/{assignment_id}/field-draft")
    def review_field_draft(
        assignment_id: str,
        metric_id: str,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return field_draft(db.snapshot()["tables"], principal, assignment_id, metric_id)

    @app.put("/api/v1/review-forms/{form_id}/responses/{metric_id}")
    def review_response_write(
        form_id: str,
        metric_id: str,
        payload: ReviewResponseWrite,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return save_response(
            db,
            principal,
            form_id,
            metric_id,
            payload.version,
            payload.response_text,
            payload.human_score,
            payload.rationale,
            payload.evidence_ids,
        )

    @app.post("/api/v1/review-forms/{form_id}/submit")
    def review_form_submit(
        form_id: str,
        payload: ReviewSubmit,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return submit_form(db, principal, form_id, payload.version, business_now())

    @app.post("/api/v1/review-forms/{form_id}/return")
    def review_form_return(
        form_id: str,
        payload: ReviewReturn,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return return_form(
            db, principal, form_id, payload.expected_version, payload.reason, business_now()
        )

    @app.post("/api/v1/review-cycles/{cycle_id}/results/{employee_id}/approve")
    def review_approve(
        cycle_id: str,
        employee_id: str,
        payload: ReviewApproval,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return approve_result(
            db,
            principal,
            cycle_id,
            employee_id,
            payload.final_score,
            payload.rationale,
            business_now(),
        )

    @app.post("/api/v1/reviews/results/{result_id}/publish")
    def review_publish(
        result_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return publish_result(db, principal, result_id, business_now())

    @app.post("/api/v1/reviews/results/{result_id}/correct", status_code=201)
    def review_correct(
        result_id: str,
        payload: ReviewCorrection,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return correct_result(
            db,
            principal,
            result_id,
            payload.expected_version,
            payload.final_score,
            payload.reason,
            business_now(),
        )

    @app.get("/api/v1/reviews/results/{result_id}/history")
    def review_result_history(
        result_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        tables = db.snapshot()["tables"]
        result = find(tables["review_results"], result_id)
        if not result or result["organisation_id"] != principal["organisationId"]:
            raise HTTPException(404, "Result not found")
        review_result_detail(result_id, principal, db)
        return sorted(
            [
                row
                for row in tables["review_results"]
                if row["cycle_id"] == result["cycle_id"]
                and row["employee_id"] == result["employee_id"]
                and (principal["role"] == "ADMIN" or row.get("published_at"))
            ],
            key=lambda row: row["result_version"],
        )

    @app.get("/api/v1/reviews/results/{result_id}")
    def review_result_detail(
        result_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        tables = db.snapshot()["tables"]
        result = find(tables["review_results"], result_id)
        if not result or result["organisation_id"] != principal["organisationId"]:
            raise HTTPException(404, "Result not found")
        if (
            principal["role"] != "ADMIN"
            and principal["employeeId"] != result["employee_id"]
            and not any(
                row["cycle_id"] == result["cycle_id"]
                and row["employee_id"] == result["employee_id"]
                and row["reviewer_id"] == principal["employeeId"]
                and row["state"] != "REPLACED"
                for row in tables["review_assignments"]
            )
        ):
            raise HTTPException(404, "Result not found")
        if principal["role"] != "ADMIN" and not result.get("published_at"):
            raise HTTPException(404, "Result not found")
        return result

    @app.post("/api/v1/exports", status_code=201)
    def export_create(
        payload: ExportCreate, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        return create_export(
            db,
            principal,
            payload.result_id,
            payload.format.lower(),
            config.absolute(config.exports_dir),
            object_storage=app.state.object_storage,
        )

    @app.post("/api/v1/review-cycles/{cycle_id}/exports", status_code=201)
    def review_cycle_export_create(
        cycle_id: str,
        payload: CycleExportCreate,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        return create_export(
            db,
            principal,
            cycle_id,
            payload.format,
            config.absolute(config.exports_dir),
            resource_type="review_cycle",
            object_storage=app.state.object_storage,
        )

    @app.get("/api/v1/exports/{export_id}")
    def export_detail(export_id: str, principal: dict = Depends(actor), db: Store = Depends(store)):
        return export_details(
            db,
            principal,
            export_id,
            config.absolute(config.exports_dir),
            object_storage=app.state.object_storage,
        )

    @app.get("/api/v1/exports/{export_id}/download")
    def export_download(
        export_id: str, principal: dict = Depends(actor), db: Store = Depends(store)
    ):
        job, content = get_export(
            db,
            principal,
            export_id,
            config.absolute(config.exports_dir),
            object_storage=app.state.object_storage,
        )
        return stored_file_response(
            content, media_type=MIME[job["format"]], filename=f"acuityflow-review.{job['format']}"
        )

    @app.post("/api/v1/review-forms/{form_id}/attachments", status_code=201)
    async def attachment_upload_route(
        form_id: str,
        request: Request,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > MAX_BYTES:
                raise HTTPException(413, "Attachment exceeds 2 MB")
        return await asyncio.to_thread(
            attachment_upload,
            db,
            principal,
            form_id,
            bytes(content),
            request.headers.get("content-type", ""),
            config.absolute(config.attachments_dir),
            object_storage=app.state.object_storage,
        )

    @app.get("/api/v1/attachments/{attachment_id}/download")
    def attachment_download_route(
        attachment_id: str,
        principal: dict = Depends(actor),
        db: Store = Depends(store),
    ):
        attachment, content = attachment_download(
            db,
            principal,
            attachment_id,
            config.absolute(config.attachments_dir),
            object_storage=app.state.object_storage,
        )
        suffix = MIME_EXTENSIONS[attachment["media_type"]]
        return stored_file_response(
            content, media_type=attachment["media_type"], filename=f"review-attachment{suffix}"
        )

    @app.get("/api/v1/audit")
    def audit_events(limit: int = 50, principal: dict = Depends(actor), db: Store = Depends(store)):
        if principal["role"] != "ADMIN":
            raise HTTPException(403, "Admin audit access required")
        if not 1 <= limit <= 100:
            raise HTTPException(422, "Limit must be between 1 and 100")
        events = [
            row
            for row in db.snapshot()["tables"]["audit_events"]
            if row["organisation_id"] == principal["organisationId"]
        ]
        return sorted(events, key=lambda row: (row["occurred_at"], row["id"]), reverse=True)[:limit]

    if not config.legacy_api_enabled:
        app.router.routes[:] = [
            route for route in app.routes if not getattr(route, "path", "").startswith("/api/v1/")
        ]
    install_api_contract(app)
    return app


app = create_app()
