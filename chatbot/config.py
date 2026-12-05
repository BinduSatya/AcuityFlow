from functools import lru_cache
import os
from pathlib import Path
from urllib.parse import quote

import boto3
from botocore.exceptions import ProfileNotFound
from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"
if not ENV_FILE.is_file():
    ENV_FILE = ROOT.parent / ".env.chatbot"
_file_settings = dotenv_values(ENV_FILE)


def _setting(name: str, default: str) -> str:
    # Project-local settings win over inherited shell defaults, notably AWS_PROFILE.
    return os.getenv(f"APP_{name}") or _file_settings.get(name) or os.getenv(name) or default


def _analytics_database_url() -> str:
    configured_url = _setting("ANALYTICS_DATABASE_URL", "")
    if configured_url:
        return configured_url
    host = _setting("ANALYTICS_DB_HOST", _setting("HOST", ""))
    database = _setting("ANALYTICS_DB_NAME", _setting("DATABASE", ""))
    username = _setting("ANALYTICS_DB_USERNAME", _setting("USERNAME", ""))
    password = _setting("ANALYTICS_DB_PASSWORD", _setting("PASSWORD", ""))
    port = _setting("ANALYTICS_DB_PORT", _setting("PORT", "5432"))
    if not all((host, database, username, password)):
        return ""
    if not port.isdecimal() or not 1 <= int(port) <= 65535:
        return ""
    return (
        f"postgresql://{quote(username, safe='')}:{quote(password, safe='')}"
        f"@{quote(host, safe=':[]')}:{port}/{quote(database, safe='')}"
    )


class Settings:
    aws_profile: str = _setting("AWS_PROFILE", "hackathon")
    aws_region: str = _setting("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "ap-southeast-2"))
    # Nova Pro is available in Sydney; Nova Premier is not listed for this region.
    bedrock_model_id: str = _setting("BEDROCK_MODEL_ID", "amazon.nova-pro-v1:0")
    bedrock_knowledge_base_id: str = _setting("BEDROCK_KNOWLEDGE_BASE_ID", "")
    agentcore_memory_id: str = _setting("AGENTCORE_MEMORY_ID", "")
    analytics_database_url: str = _analytics_database_url()
    analytics_discovery_schemas: list[str] = [
        schema.strip() for schema in _setting("ANALYTICS_DISCOVERY_SCHEMAS", "").split(",") if schema.strip()
    ]
    s3_bucket: str = _setting("ACUITYFLOW_S3_BUCKET", "")
    bedrock_vector_store: str = _setting("BEDROCK_VECTOR_STORE", "s3_vectors")
    app_host: str = _setting("APP_HOST", "127.0.0.1")
    app_port: int = int(_setting("APP_PORT", "8000"))


@lru_cache
def get_settings() -> Settings:
    return Settings()


def aws_session() -> boto3.Session:
    settings = get_settings()
    try:
        session = boto3.Session(profile_name=settings.aws_profile, region_name=settings.aws_region)
    except ProfileNotFound:
        session = None
    if session is not None and session.get_credentials() is not None:
        return session

    access_key = _setting("ACCESS_KEY", "")
    secret_key = _setting("SECRET_KEY", "")
    if access_key and secret_key:
        return boto3.Session(
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            aws_session_token=_setting("AWS_SESSION_TOKEN", "") or None,
            region_name=settings.aws_region,
        )
    return boto3.Session(region_name=settings.aws_region)
