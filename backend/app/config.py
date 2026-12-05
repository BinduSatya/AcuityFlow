from datetime import datetime
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    # .env.local (git-ignored) overrides .env for machine-specific local settings.
    model_config = SettingsConfigDict(
        env_file=(BASE / ".env", BASE / ".env.local"), extra="ignore", populate_by_name=True
    )

    app_env: str = "development"
    frontend_origin: str = "http://localhost:5173"
    # Comma-separated origins also allowed to call the API (e.g. a local dev
    # frontend talking to a backend whose FRONTEND_ORIGIN is the hosted URL).
    extra_frontend_origins: str = ""
    demo_password: str = "AcuityFlowDemo!2026"
    seed_file: Path = Path("data/seed/acuityflow_demo_8_users.json")
    database_url: str = ""
    legacy_api_enabled: bool = True
    cookie_secure: bool = False
    runtime_file: Path = Path("data/runtime/state.json")
    s3_state_bucket: str = ""
    s3_state_key: str = "acuityflow/state.json"
    s3_region: str = "ap-southeast-2"
    s3_profile: str = ""
    exports_dir: Path = Path("data/runtime/exports")
    attachments_dir: Path = Path("data/runtime/attachments")
    s3_enabled: bool = False
    s3_bucket: str = Field(
        default="", validation_alias=AliasChoices("S3_BUCKET", "S3_STATE_BUCKET")
    )
    aws_region: str = Field(
        default="", validation_alias=AliasChoices("AWS_REGION", "AWS_DEFAULT_REGION", "S3_REGION")
    )
    s3_kms_key_id: str = ""
    aws_access_key_id: SecretStr | None = None
    aws_secret_access_key: SecretStr | None = None
    aws_session_token: SecretStr | None = None
    demo_now: str = "2026-12-03T18:05:00+05:30"
    clock_mode: str = "fixed"
    provider_mode: str = "simulated"
    ai_mode: str = "deterministic"
    notification_mode: str = "local"
    google_mail_sender: str = "rishendra.tiruveedhula@bizacuity.com"
    google_app_password: SecretStr | None = None
    sprint_teams_webhooks: SecretStr | None = None
    sprint_summary_hour: int = Field(default=19, ge=0, le=23)
    google_chat_endpoint_url: str = ""
    google_chat_invoker_email: str = ""
    google_chat_service_account_json: SecretStr | None = None
    google_chat_users: dict[str, str] = Field(default_factory=dict)
    google_chat_sprint_days: int = Field(default=2, ge=0, le=30)
    google_chat_review_hours: int = Field(default=48, ge=1, le=720)
    google_chat_bedrock_model_id: str = ""
    google_chat_bedrock_region: str = ""
    chatbot_bedrock_model_id: str = ""
    # Review suggestions fall back to the chatbot or Google Chat model when blank.
    review_bedrock_model_id: str = ""
    review_bedrock_region: str = ""

    @field_validator("google_chat_users")
    @classmethod
    def _chat_users(cls, users: dict[str, str]) -> dict[str, str]:
        normalized = {email.strip().lower(): user for email, user in users.items()}
        if (
            len(normalized) != len(users)
            or len(set(users.values())) != len(users)
            or any("@" not in email for email in normalized)
            or any(not user.isascii() or not user.isdecimal() for user in users.values())
        ):
            raise ValueError("Map each employee email to a distinct numeric Google Chat user ID")
        return normalized

    github_token: str = ""
    github_webhook_secret: str = ""
    github_app_id: str = ""
    github_private_key: str = ""
    github_private_key_path: str = ""
    github_installation_id: int | None = None
    github_org: str = ""

    @field_validator("github_installation_id", mode="before")
    @classmethod
    def _empty_installation_id(cls, value):
        return None if value == "" else value

    github_client_id: str = ""
    github_client_secret: str = ""
    github_callback_url: str = ""
    # Public GitHub App name from https://github.com/apps/<slug>. Enables the
    # install step after Connect GitHub and the "Manage repository access" link.
    github_app_slug: str = ""
    github_token_encryption_key: str = ""
    session_signing_secret: str = ""
    scheduler_enabled: bool = False
    scheduler_interval_seconds: int = 60
    session_ttl_minutes: int = 480

    @property
    def allowed_origins(self) -> list[str]:
        extra = [o.strip().rstrip("/") for o in self.extra_frontend_origins.split(",")]
        return list(dict.fromkeys([self.frontend_origin.rstrip("/"), *filter(None, extra)]))

    def absolute(self, path: Path) -> Path:
        return path if path.is_absolute() else BASE / path

    def business_now(self) -> datetime:
        if self.clock_mode == "fixed":
            return datetime.fromisoformat(self.demo_now)
        return datetime.now().astimezone()

    @property
    def google_chat_enabled(self) -> bool:
        return bool(
            self.google_chat_users
            and self.google_chat_service_account_json
            and self.google_chat_service_account_json.get_secret_value()
        )

    def validate_deployment(self) -> None:
        if not self.legacy_api_enabled:
            if not self.database_url:
                raise RuntimeError("The native API requires PostgreSQL")
            if self.app_env != "development" and not self.cookie_secure:
                raise RuntimeError("Hosted native deployments require COOKIE_SECURE=true")
            if self.scheduler_enabled:
                raise RuntimeError("Use the standalone worker when the legacy API is disabled")
            if not 10 <= self.scheduler_interval_seconds <= 3600:
                raise RuntimeError("Scheduler interval must be between 10 and 3600 seconds")
            return
        if self.s3_state_bucket and (not self.s3_state_key or self.s3_state_key.startswith("/")):
            raise RuntimeError("S3_STATE_KEY must be a non-empty relative object key")
        if self.app_env != "development":
            raise RuntimeError("JSON demo backend is restricted to development")
        if len(self.session_signing_secret) < 32:
            raise RuntimeError("Set SESSION_SIGNING_SECRET to at least 32 random characters")
        if not 1 <= self.session_ttl_minutes <= 480:
            raise RuntimeError("SESSION_TTL_MINUTES must be between 1 and 480")
        if len(self.demo_password) < 12:
            raise RuntimeError(
                "Set DEMO_PASSWORD to at least 12 characters before bootstrap or startup"
            )
        if self.provider_mode != "simulated":
            raise RuntimeError("Only the simulated provider is implemented")
        if self.ai_mode != "deterministic" or self.notification_mode != "local":
            raise RuntimeError("Only deterministic AI and local notification are implemented")
        if not 10 <= self.scheduler_interval_seconds <= 3600:
            raise RuntimeError("Scheduler interval must be between 10 and 3600 seconds")
        if self.clock_mode not in {"fixed", "realtime"}:
            raise RuntimeError("CLOCK_MODE must be fixed or realtime")
