from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE / ".env", extra="ignore")

    app_env: str = "development"
    frontend_origin: str = "http://localhost:5173"
    demo_password: str = "AcuityFlowDemo!2026"
    seed_file: Path = Path("data/seed/acuityflow_demo_8_users.json")
    runtime_file: Path = Path("data/runtime/state.json")
    s3_state_bucket: str = ""
    s3_state_key: str = "acuityflow/state.json"
    s3_region: str = "ap-southeast-2"
    s3_profile: str = ""
    exports_dir: Path = Path("data/runtime/exports")
    attachments_dir: Path = Path("data/runtime/attachments")
    demo_now: str = "2026-12-03T18:05:00+05:30"
    clock_mode: str = "fixed"
    provider_mode: str = "simulated"
    ai_mode: str = "deterministic"
    notification_mode: str = "local"
    github_token: str = ""
    github_webhook_secret: str = ""
    github_client_id: str = ""
    github_client_secret: str = ""
    github_callback_url: str = ""
    github_token_encryption_key: str = ""
    session_signing_secret: str = ""
    scheduler_enabled: bool = False
    scheduler_interval_seconds: int = 60
    session_ttl_minutes: int = 480

    def absolute(self, path: Path) -> Path:
        return path if path.is_absolute() else BASE / path

    def validate_deployment(self) -> None:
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
