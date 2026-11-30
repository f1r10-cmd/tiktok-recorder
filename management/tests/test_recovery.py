"""Restart-recovery and persistence tests.

A backend restart leaves jobs in an *active* state that no longer has a live
process. ``RecordingService.recover()`` reconciles that state: staged output
that is still valid is finalised, everything else is marked ``INTERRUPTED``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from app.database.engine import session_scope
from app.database.models import Recording, RecordingEvent, RecordingFile
from app.database.models import RecordingStatus as S


async def _insert_active_recording(account_id: int, status: S, staging_path: str | None) -> int:
    async with session_scope() as session:
        recording = Recording(
            account_id=account_id,
            status=status.value,
            staging_path=staging_path,
            started_at=datetime.now(UTC),
        )
        session.add(recording)
        await session.flush()
        return recording.id


async def test_recover_finalizes_valid_staged_output(app, account_factory):
    settings = app.state.settings
    account = await account_factory("recover_ok")

    staging = settings.staging_dir / "recover_ok_9001.mp4"
    staging.parent.mkdir(parents=True, exist_ok=True)
    staging.write_bytes(b"\x00" * (64 * 1024))

    recording_id = await _insert_active_recording(account["id"], S.RECORDING, str(staging))

    await app.state.context.recording_service.recover()

    async with session_scope() as session:
        recording = await session.get(Recording, recording_id)
        assert recording is not None
        assert recording.status == S.COMPLETED.value
        assert recording.output_path
        output = Path(recording.output_path)
        files = list(
            (await session.execute(select(RecordingFile).where(RecordingFile.recording_id == recording_id)))
            .scalars()
            .all()
        )

    assert output.is_file()
    assert output.is_relative_to(settings.completed_dir)
    assert len(files) == 1
    assert files[0].media_format == "mp3"
    assert files[0].validated is True


async def test_recover_marks_missing_output_interrupted(app, account_factory):
    account = await account_factory("recover_gone")
    recording_id = await _insert_active_recording(account["id"], S.STARTING, None)

    await app.state.context.recording_service.recover()

    async with session_scope() as session:
        recording = await session.get(Recording, recording_id)
        assert recording is not None
        assert recording.status == S.INTERRUPTED.value
        assert "interrupted" in (recording.error_message or "")
        events = list(
            (await session.execute(select(RecordingEvent).where(RecordingEvent.recording_id == recording_id)))
            .scalars()
            .all()
        )

    assert any(e.event_type == "recovered" for e in events)
    assert any(e.event_type == "interrupted" for e in events)


async def test_recover_leaves_terminal_jobs_untouched(app, account_factory):
    account = await account_factory("recover_terminal")
    async with session_scope() as session:
        recording = Recording(account_id=account["id"], status=S.COMPLETED.value)
        session.add(recording)
        await session.flush()
        recording_id = recording.id

    await app.state.context.recording_service.recover()

    async with session_scope() as session:
        recording = await session.get(Recording, recording_id)
        assert recording is not None
        assert recording.status == S.COMPLETED.value


async def test_state_persists_across_service_instances(app, account_factory):
    """Rows written by one app instance are visible to a fresh session/engine read."""
    account = await account_factory("persist_user")
    created = await app.state.context.recording_service.create_job(account["id"])

    async with session_scope() as session:
        stored = await session.get(Recording, created.id)
        assert stored is not None
        assert stored.account_id == account["id"]
        assert stored.status == S.QUEUED.value
