"""Check the configured bearer value."""

from __future__ import annotations

import secrets

from fastapi import HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from mimir.config import get_settings

security = HTTPBearer(auto_error=False)


async def require_auth(request: Request) -> str:
    """FastAPI dependency. Returns the user identifier on success.

    Every authenticated request maps to the single
    auth_token owner. The identifier is the literal string "owner".
    """
    settings = get_settings()

    if not settings.auth_required:
        return "anonymous"

    creds: HTTPAuthorizationCredentials | None = await security(request)
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": {
                    "message": "Missing or invalid Authorization header. Expected: Bearer <token>",
                    "type": "invalid_request_error",
                    "code": "missing_authorization",
                }
            },
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not secrets.compare_digest(creds.credentials.encode(), settings.auth_token.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": {
                    "message": "Invalid bearer token.",
                    "type": "invalid_request_error",
                    "code": "invalid_token",
                }
            },
            headers={"WWW-Authenticate": "Bearer"},
        )

    return "owner"
