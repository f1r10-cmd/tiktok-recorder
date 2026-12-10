"""Account schemas."""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

# TikTok usernames: letters, digits, underscore, dot; 2..32 chars.
USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{2,32}$")


def normalize_username(value: str) -> str:
    """Trim whitespace and remove a single leading @ (matches recorder behaviour)."""
    cleaned = (value or "").strip()
    if cleaned.startswith("@"):
        cleaned = cleaned[1:]
    return cleaned.strip()


class AccountBase(BaseModel):
    username: str
    enabled: bool = True
    note: str | None = None

    @field_validator("username")
    @classmethod
    def _validate_username(cls, v: str) -> str:
        cleaned = normalize_username(v)
        if not USERNAME_RE.match(cleaned):
            raise ValueError("username must be 2-32 characters of letters, digits, '_' or '.' (no spaces)")
        return cleaned


class AccountCreate(AccountBase):
    pass


class AccountUpdate(BaseModel):
    username: str | None = None
    enabled: bool | None = None
    note: str | None = None

    @field_validator("username")
    @classmethod
    def _validate_username(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_username(v)
        if not USERNAME_RE.match(cleaned):
            raise ValueError("username must be 2-32 characters of letters, digits, '_' or '.' (no spaces)")
        return cleaned


class AccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    enabled: bool
    note: str | None = None
    created_at: datetime
    updated_at: datetime
    # Derived, non-persisted fields.
    state: str = "idle"
    active_recording_id: int | None = None
    monitor_status: str = "disabled"
    monitor_checked_at: datetime | None = None
    monitor_next_check_at: datetime | None = None
    monitor_error: str | None = None


class BulkImportRequest(BaseModel):
    usernames: list[str] = []


class BulkImportResult(BaseModel):
    imported: list[str] = []
    skipped_duplicates: list[str] = []
    invalid: list[str] = []
