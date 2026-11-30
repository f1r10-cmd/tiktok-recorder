"""Recording, event and file schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.database.models import RecordingStatus


class RecordingCreate(BaseModel):
    account_id: int
    priority: int = 0


class RecordingUpdate(BaseModel):
    priority: int | None = None


class RecordingEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    recording_id: int
    event_type: str
    message: str | None = None
    created_at: datetime


class RecordingFileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    recording_id: int
    filename: str
    media_format: str
    size_bytes: int | None = None
    duration_seconds: float | None = None
    validated: bool
    created_at: datetime


class RecordingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_id: int
    account_username: str | None = None
    status: str
    priority: int
    trigger: str
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_seconds: float | None = None
    file_size: int | None = None
    process_id: int | None = None
    exit_code: int | None = None
    error_message: str | None = None
    has_output: bool = False


class RecordingDetail(RecordingRead):
    events: list[RecordingEventRead] = Field(default_factory=list)
    files: list[RecordingFileRead] = Field(default_factory=list)


class RecordingListResponse(BaseModel):
    total: int
    items: list[RecordingRead]


class PriorityUpdate(BaseModel):
    priority: int

    @field_validator("priority")
    @classmethod
    def _bounds(cls, v: int) -> int:
        return max(-100, min(100, v))


class RecordingStatusFilter(BaseModel):
    status: RecordingStatus | None = None
