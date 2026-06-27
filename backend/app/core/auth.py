import logging
import secrets

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.core.workspace import DEFAULT_WORKSPACE, load_workspace_keys

logger = logging.getLogger(__name__)

API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)


async def verify_api_key(api_key: str | None = Security(API_KEY_HEADER)) -> str:
    """Validate X-API-Key and return the workspace_id for data scoping."""
    mapping = load_workspace_keys()
    if not mapping:
        logger.warning(
            "No API keys configured — API endpoints are unauthenticated. "
            "Set API_KEY or WORKSPACE_API_KEYS before exposing this service."
        )
        return DEFAULT_WORKSPACE

    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    for expected_key, workspace_id in mapping.items():
        if secrets.compare_digest(api_key, expected_key):
            return workspace_id

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing API key",
        headers={"WWW-Authenticate": "ApiKey"},
    )
