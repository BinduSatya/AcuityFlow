"""Boto3 clients for AgentCore Memory's control and data planes."""
from functools import lru_cache

from agents.orchestrator import _session
from config import get_settings


@lru_cache
def get_data_client():
    settings = get_settings()
    if not settings.agentcore_memory_id:
        raise RuntimeError("AGENTCORE_MEMORY_ID is not configured.")
    return _session().client("bedrock-agentcore", region_name=settings.aws_region)


def get_memory_id() -> str:
    memory_id = get_settings().agentcore_memory_id
    if not memory_id:
        raise RuntimeError("AGENTCORE_MEMORY_ID is not configured.")
    return memory_id
