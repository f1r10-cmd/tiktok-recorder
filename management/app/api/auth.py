"""Authentication endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import AuthManager, get_auth, require_user
from app.config import Settings
from app.schemas.auth import LoginRequest, TokenResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/status")
async def auth_status(request: Request) -> dict[str, object]:
    settings: Settings = request.app.state.settings
    return {
        "auth_enabled": settings.auth_enabled,
        "username_hint": settings.admin_username if settings.auth_enabled else None,
    }


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, request: Request) -> TokenResponse:
    settings: Settings = request.app.state.settings
    if not settings.auth_enabled:
        raise HTTPException(status_code=400, detail="authentication is disabled")
    auth: AuthManager = get_auth(request)
    if not auth.authenticate(payload.username, payload.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
    token, expires_at = auth.issue_token(payload.username)
    import time

    return TokenResponse(
        access_token=token,
        expires_in=max(0, expires_at - int(time.time())),
        username=payload.username,
    )


@router.get("/me")
async def me(user: str = Depends(require_user)) -> dict[str, str]:
    return {"username": user}


@router.post("/logout")
async def logout(user: str = Depends(require_user)) -> dict[str, bool]:
    # Tokens are stateless; the client discards its copy.
    return {"ok": True}
