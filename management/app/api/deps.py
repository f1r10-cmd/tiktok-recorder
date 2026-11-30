"""FastAPI dependencies: application context access and authentication."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings
from app.context import AppContext
from app.security import create_token, decode_token, hash_password, verify_password

_bearer = HTTPBearer(auto_error=False)


class AuthManager:
    """Single-operator authentication suitable for LAN use.

    The password is hashed with scrypt at startup; session tokens are signed
    HMAC tokens carrying an expiry (no server-side session store required).
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.password_hash = hash_password(settings.admin_password)

    def authenticate(self, username: str, password: str) -> bool:
        if username != self.settings.admin_username:
            return False
        return verify_password(password, self.password_hash)

    def issue_token(self, username: str) -> tuple[str, int]:
        ttl = self.settings.session_ttl_minutes * 60
        return create_token(username, self.settings.secret_key, ttl)

    def verify_token(self, token: str | None) -> str | None:
        if not token:
            return None
        session = decode_token(token, self.settings.secret_key)
        return session.username if session else None


def get_context(request: Request) -> AppContext:
    context = getattr(request.app.state, "context", None)
    if context is None:  # pragma: no cover - only before startup
        raise HTTPException(status_code=503, detail="application is starting up")
    return context


def get_auth(request: Request) -> AuthManager:
    auth = getattr(request.app.state, "auth", None)
    if auth is None:  # pragma: no cover - only before startup
        raise HTTPException(status_code=503, detail="application is starting up")
    return auth


def optional_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str | None:
    settings: Settings = request.app.state.settings
    if not settings.auth_enabled:
        return "anonymous"
    token = credentials.credentials if credentials else request.query_params.get("token")
    return get_auth(request).verify_token(token)


def require_user(user: str | None = Depends(optional_user)) -> str:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_user_query(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    token: str | None = Query(default=None, include_in_schema=False),
) -> str:
    """Auth for browser navigations (downloads) that cannot set headers."""
    user = optional_user(request, credentials)
    if user is None and token:
        user = get_auth(request).verify_token(token)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="authentication required")
    return user
