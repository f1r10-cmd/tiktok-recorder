"""Recording lifecycle and state machine.

The service owns the explicit state machine, persists every transition as a
``RecordingEvent``, supervises the recorder child process, and finalises output
into a validated MP3.

Legal transitions are defined in :data:`ALLOWED_TRANSITIONS`; every other
transition is rejected.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import desc, func, select, update

from app.config import Settings
from app.database.engine import session_scope
from app.database.models import (
    ACTIVE_STATUSES,
    TERMINAL_STATUSES,
    Account,
    LiveLatch,
    Recording,
    RecordingEvent,
    RecordingFile,
)
from app.database.models import (
    RecordingStatus as S,
)
from app.events import bus, envelope
from app.schemas.recording import PriorityUpdate  # noqa: F401  (public API surface)
from app.services.errors import ConflictError, NotFoundError, RecorderUnavailableError, ValidationError
from app.services.file_service import FileService
from app.services.process_manager import ProcessManager, ProcessStartError
from app.services.recorder_adapter import (
    EXIT_FFMPEG_MISSING,
    EXIT_NOT_LIVE,
    RecorderAdapter,
)

logger = logging.getLogger(__name__)

MIN_MEDIA_BYTES = 16 * 1024

ALLOWED_TRANSITIONS: dict[S, set[S]] = {
    S.QUEUED: {S.STARTING, S.CANCELLED, S.FAILED},
    S.STARTING: {S.RECORDING, S.FINALIZING, S.STOPPING, S.FAILED, S.INTERRUPTED},
    S.RECORDING: {S.STOPPING, S.FINALIZING, S.FAILED, S.INTERRUPTED},
    S.STOPPING: {S.FINALIZING, S.FAILED, S.INTERRUPTED},
    S.FINALIZING: {S.VALIDATING, S.FAILED, S.INTERRUPTED},
    S.VALIDATING: {S.COMPLETED, S.FAILED},
    S.COMPLETED: set(),
    S.FAILED: set(),
    S.CANCELLED: set(),
    S.INTERRUPTED: set(),
}

_STATUS_MESSAGES = {
    S.QUEUED: "queued",
    S.STARTING: "starting recorder",
    S.RECORDING: "recording in progress",
    S.STOPPING: "stop requested",
    S.FINALIZING: "finalising output",
    S.VALIDATING: "validating output",
    S.COMPLETED: "completed",
    S.FAILED: "failed",
    S.CANCELLED: "cancelled",
    S.INTERRUPTED: "interrupted",
}


class RecordingService:
    def __init__(
        self,
        settings: Settings,
        adapter: RecorderAdapter,
        process_manager: ProcessManager,
        file_service: FileService,
    ) -> None:
        self.settings = settings
        self.adapter = adapter
        self.pm = process_manager
        self.files = file_service
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self._creation_lock = asyncio.Lock()

    # -- helpers ----------------------------------------------------------
    @staticmethod
    async def _add_event(
        session, recording_id: int, event_type: str, message: str | None = None, data: str | None = None
    ) -> None:
        session.add(
            RecordingEvent(recording_id=recording_id, event_type=event_type, message=message, data=data)
        )

    async def _publish(self, event_type: str, recording_id: int, **data) -> None:
        await bus.publish(envelope(event_type, data, recording_id=recording_id))

    async def _record_status(
        self, recording: Recording, status: S, message: str | None = None, *, enforce: bool = True
    ) -> None:
        current = S(recording.status)
        if current == status:
            return
        if enforce and status not in ALLOWED_TRANSITIONS.get(current, set()):
            raise ValidationError(f"illegal transition {current.value} -> {status.value}")
        recording.status = status.value
        recording.updated_at = datetime.now(UTC)

    # -- queries ----------------------------------------------------------
    async def get(self, recording_id: int, *, with_relations: bool = False) -> Recording:
        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is None:
                raise NotFoundError(f"recording {recording_id} not found")
            if with_relations:
                await session.refresh(recording, ["events", "files"])
            return recording

    async def get_detail(
        self, recording_id: int
    ) -> tuple[Recording, str | None, list[RecordingEvent], list[RecordingFile]]:
        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is None:
                raise NotFoundError(f"recording {recording_id} not found")
            username = await session.scalar(
                select(Account.username).where(Account.id == recording.account_id)
            )
            events = list(
                (
                    await session.execute(
                        select(RecordingEvent)
                        .where(RecordingEvent.recording_id == recording_id)
                        .order_by(RecordingEvent.created_at.asc(), RecordingEvent.id.asc())
                    )
                )
                .scalars()
                .all()
            )
            files = list(
                (
                    await session.execute(
                        select(RecordingFile).where(RecordingFile.recording_id == recording_id)
                    )
                )
                .scalars()
                .all()
            )
            return recording, username, events, files

    async def list_recordings(
        self,
        *,
        status: str | None = None,
        account_id: int | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[int, list[tuple[Recording, str | None]]]:
        async with session_scope() as session:
            stmt = select(Recording, Account.username).join(Account, Account.id == Recording.account_id)
            count_stmt = select(func.count(Recording.id))
            if status:
                stmt = stmt.where(Recording.status == status)
                count_stmt = count_stmt.where(Recording.status == status)
            if account_id is not None:
                stmt = stmt.where(Recording.account_id == account_id)
                count_stmt = count_stmt.where(Recording.account_id == account_id)
            if search:
                pattern = f"%{search.strip().lower()}%"
                stmt = stmt.where(func.lower(Account.username).like(pattern))
                count_stmt = count_stmt.join(Account, Account.id == Recording.account_id).where(
                    func.lower(Account.username).like(pattern)
                )
            stmt = stmt.order_by(desc(Recording.created_at), desc(Recording.id)).limit(limit).offset(offset)
            total = (await session.execute(count_stmt)).scalar_one()
            rows = (await session.execute(stmt)).all()
            return total, [(row[0], row[1]) for row in rows]

    async def queue_items(self) -> list[tuple[Recording, str | None]]:
        async with session_scope() as session:
            stmt = (
                select(Recording, Account.username)
                .join(Account, Account.id == Recording.account_id)
                .where(Recording.status == S.QUEUED.value)
                .order_by(desc(Recording.priority), Recording.created_at.asc(), Recording.id.asc())
            )
            rows = (await session.execute(stmt)).all()
            return [(row[0], row[1]) for row in rows]

    async def active_recordings(self) -> list[tuple[Recording, str | None]]:
        async with session_scope() as session:
            stmt = (
                select(Recording, Account.username)
                .join(Account, Account.id == Recording.account_id)
                .where(Recording.status.in_([s.value for s in ACTIVE_STATUSES]))
                .order_by(Recording.created_at.asc())
            )
            rows = (await session.execute(stmt)).all()
            return [(row[0], row[1]) for row in rows]

    async def counts(self) -> dict[str, int]:
        async with session_scope() as session:
            rows = (
                await session.execute(
                    select(Recording.status, func.count(Recording.id)).group_by(Recording.status)
                )
            ).all()
            result = {str(status): count for status, count in rows}
        result["active"] = sum(result.get(s.value, 0) for s in ACTIVE_STATUSES)
        result["queued"] = result.get(S.QUEUED.value, 0)
        return result

    # -- job creation -----------------------------------------------------
    async def create_job(
        self, account_id: int, *, priority: int = 0, trigger: str = "manual",
        expected_username: str | None = None,
    ) -> Recording:
        async with self._creation_lock:
            return await self._create_job(
                account_id, priority=priority, trigger=trigger, expected_username=expected_username
            )

    async def _create_job(
        self, account_id: int, *, priority: int, trigger: str, expected_username: str | None
    ) -> Recording:
        if not self.adapter.is_available():
            raise RecorderUnavailableError(
                f"recorder entrypoint not found: {self.adapter.entrypoint}; build it in recorder-engine/node"
            )
        async with session_scope() as session:
            account = await session.get(Account, account_id)
            if account is None:
                raise NotFoundError(f"account {account_id} not found")
            if not account.enabled:
                raise ConflictError(f"account '{account.username}' is disabled")

            monitored = trigger == "monitor"
            if monitored:
                if account.username != expected_username:
                    raise ConflictError("monitored account changed")
                latch = await session.get(LiveLatch, account_id)
                if latch is not None and latch.username == account.username:
                    raise ConflictError("live episode already handled")

            duplicate = await session.scalar(
                select(Recording.id)
                .where(Recording.account_id == account_id)
                .where(Recording.status.in_([s.value for s in ACTIVE_STATUSES] + [S.QUEUED.value]))
                .limit(1)
            )
            if duplicate is not None:
                if monitored:
                    await session.merge(LiveLatch(account_id=account_id, username=account.username))
                    return await session.get(Recording, duplicate)
                raise ConflictError(
                    f"account '{account.username}' already has an active or queued recording (#{duplicate})"
                )

            recording = Recording(
                account_id=account_id,
                status=S.QUEUED.value,
                priority=max(-100, min(100, priority)),
                trigger=trigger,
            )
            session.add(recording)
            if monitored:
                await session.merge(LiveLatch(account_id=account_id, username=account.username))
            await session.flush()
            await self._add_event(session, recording.id, "queued", "recording job created")
            await session.refresh(recording)
            recording_id = recording.id

        await self._publish("recording.created", recording_id, status=S.QUEUED.value, account_id=account_id)
        await self._publish("queue.updated", recording_id)
        return recording

    async def observe_offline(self, account_id: int, username: str) -> None:
        """Re-arm monitoring only on a confirmed offline result."""
        cancelled = []
        async with self._creation_lock:
            async with session_scope() as session:
                account = await session.get(Account, account_id)
                if account is None or account.username != username or not account.enabled:
                    return
                latch = await session.get(LiveLatch, account_id)
                if latch is not None:
                    await session.delete(latch)
                ids = (await session.execute(
                    select(Recording.id).where(
                        Recording.account_id == account_id,
                        Recording.trigger == "monitor",
                        Recording.status == S.QUEUED.value,
                    )
                )).scalars().all()
                for recording_id in ids:
                    result = await session.execute(
                        update(Recording).where(
                            Recording.id == recording_id, Recording.status == S.QUEUED.value
                        ).values(status=S.CANCELLED.value, ended_at=datetime.now(UTC),
                                 updated_at=datetime.now(UTC))
                    )
                    if result.rowcount == 1:
                        await self._add_event(session, recording_id, "cancelled", "stream went offline")
                        cancelled.append(recording_id)
        for recording_id in cancelled:
            await self._publish("recording.cancelled", recording_id, status=S.CANCELLED.value)
            await self._publish("queue.updated", recording_id)

    # -- scheduler entry point -------------------------------------------
    async def start_job(self, recording_id: int) -> bool:
        """Claim a QUEUED job and launch the recorder. Returns True if started."""
        # Atomic claim: only one caller can flip QUEUED -> STARTING.
        async with session_scope() as session:
            result = await session.execute(
                update(Recording)
                .where(Recording.id == recording_id, Recording.status == S.QUEUED.value)
                .values(status=S.STARTING.value, updated_at=datetime.now(UTC))
            )
            if result.rowcount != 1:
                return False
            recording = await session.get(Recording, recording_id)
            if recording is None:
                return False
            account = await session.get(Account, recording.account_id)
            if recording.trigger == "monitor":
                latch = await session.get(LiveLatch, recording.account_id)
                if (not self.settings.monitor_enabled or account is None or not account.enabled
                        or latch is None or latch.username != account.username):
                    await self._record_status(recording, S.CANCELLED, enforce=False)
                    recording.ended_at = datetime.now(UTC)
                    await self._add_event(session, recording_id, "cancelled", "monitoring no longer active")
                    return False
            username = account.username if account else f"account{recording.account_id}"
            await self._add_event(session, recording_id, "start_requested", "starting recorder engine")
            container = self.adapter.validate_container(None)
            staging = self.files.staging_file(recording_id, username, container)
            log_path = self.files.log_file(recording_id)
            recording.staging_path = str(staging)
            recording.log_path = str(log_path)

        await self._publish("recording.starting", recording_id, status=S.STARTING.value)

        argv = self.adapter.build_argv(username, staging)
        env = self.adapter.build_env()
        try:
            running = await self.pm.spawn(
                key=f"recorder-{recording_id}",
                argv=argv,
                cwd=self.adapter.workdir,
                env=env,
                log_path=log_path,
            )
        except ProcessStartError as exc:
            await self._fail_and_archive(recording_id, f"could not start recorder: {exc}")
            return False

        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is not None:
                recording.process_id = running.pid
                recording.started_at = datetime.now(UTC)
                recording.updated_at = datetime.now(UTC)
                await self._add_event(session, recording_id, "started", f"recorder pid {running.pid}")

        await self._publish("recording.started", recording_id, status=S.STARTING.value, pid=running.pid)

        task = asyncio.create_task(self._supervise(recording_id, username, staging))
        self._tasks[recording_id] = task
        task.add_done_callback(lambda _t, rid=recording_id: self._tasks.pop(rid, None))
        return True

    # -- supervision ------------------------------------------------------
    async def _supervise(self, recording_id: int, username: str, staging: Path) -> None:
        key = f"recorder-{recording_id}"
        process = None
        try:
            while True:
                process = self.pm.get(key)
                if process is None:
                    break
                if process.returncode is not None:
                    break
                await self._maybe_mark_recording(recording_id, staging)
                await asyncio.sleep(1.0)

            exit_code = -1
            if process is not None and process.returncode is not None:
                exit_code = process.returncode
            else:
                try:
                    exit_code = await self.pm.wait(key)
                except KeyError:
                    exit_code = -1
            await self._on_process_exit(recording_id, username, staging, exit_code)
        except asyncio.CancelledError:  # pragma: no cover - shutdown path
            raise
        except Exception as exc:  # pragma: no cover - defensive
            logger.exception("supervisor error for recording %s", recording_id)
            await self._fail_and_archive(recording_id, f"internal supervisor error: {exc}")

    async def _maybe_mark_recording(self, recording_id: int, staging: Path) -> None:
        try:
            size = staging.stat().st_size if staging.is_file() else 0
        except OSError:
            size = 0
        if size < MIN_MEDIA_BYTES:
            return
        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is None or recording.status != S.STARTING.value:
                return
            await self._record_status(recording, S.RECORDING, "media detected in staging")
            await self._add_event(session, recording_id, "recording", f"{size} bytes written")
        await self._publish("recording.recording", recording_id, status=S.RECORDING.value, bytes=size)

    async def _on_process_exit(self, recording_id: int, username: str, staging: Path, exit_code: int) -> None:
        ended = datetime.now(UTC)
        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is None:
                return
            if recording.status in {s.value for s in TERMINAL_STATUSES}:
                return
            recording.exit_code = exit_code
            recording.ended_at = ended
            if recording.started_at is not None:
                started = recording.started_at
                if started.tzinfo is None:
                    started = started.replace(tzinfo=UTC)
                recording.duration_seconds = round((ended - started).total_seconds(), 2)
            await self._add_event(
                session, recording_id, "process_exit", f"recorder exited with code {exit_code}"
            )
            # A live broadcast can end between the status check and launch.
            # No output from an automatic NOT_LIVE attempt is not a failed recording.
            if recording.trigger == "monitor" and exit_code == EXIT_NOT_LIVE and not staging.is_file():
                await self._record_status(recording, S.CANCELLED, enforce=False)
                await self._add_event(session, recording_id, "cancelled", "stream no longer live")
                no_live = True
            else:
                await self._record_status(recording, S.FINALIZING, "process exited")
                no_live = False

        if no_live:
            await self._publish("recording.cancelled", recording_id, status=S.CANCELLED.value)
            return

        await self._publish(
            "recording.finalizing", recording_id, status=S.FINALIZING.value, exit_code=exit_code
        )
        await self._finalize(recording_id, username, staging, exit_code)

    # -- finalisation -----------------------------------------------------
    async def _finalize(self, recording_id: int, username: str, staging: Path, exit_code: int) -> None:
        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is None or recording.status in {s.value for s in TERMINAL_STATUSES}:
                return
            await self._record_status(recording, S.VALIDATING, "validating output")
            await self._add_event(session, recording_id, "validating", "checking recorded output")
        await self._publish("recording.validating", recording_id, status=S.VALIDATING.value)

        # 1. Probe the staged video container.
        probe = self.files.probe(staging)

        if not probe.ok:
            reason = self._failure_reason(exit_code, probe.reason)
            await self._fail_and_archive(recording_id, reason)
            return

        # 2. Convert to MP3 if the source is not already MP3.
        mp3_path = staging.with_suffix(".mp3")
        if staging.suffix.lower() != ".mp3":
            ok, error = await self.files.convert_to_mp3(staging, mp3_path, key=f"convert-{recording_id}")
            if not ok:
                await self._fail_and_archive(recording_id, f"MP3 conversion failed: {error}")
                return
        else:
            mp3_path = staging

        # 3. Validate the MP3 itself.
        mp3_probe = self.files.probe(mp3_path)
        if not mp3_probe.ok:
            mp3_path.unlink(missing_ok=True)
            await self._fail_and_archive(recording_id, f"MP3 validation failed: {mp3_probe.reason}")
            return

        # 4. Move into the completed tree (never overwriting).
        target = self.files.completed_path(username, recording_id)
        try:
            self.files.move_validated(mp3_path, target)
        except OSError as exc:
            await self._fail_and_archive(recording_id, f"could not store recording: {exc}")
            return

        size = self.files.file_size(target)
        duration = mp3_probe.duration

        # The staged source video is redundant once the MP3 is validated.
        if staging.exists() and staging != mp3_path:
            if self.settings.delete_source_after_conversion:
                staging.unlink(missing_ok=True)
            else:
                self.files.archive_source(staging, recording_id)

        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is None:
                return
            recording.output_path = str(target)
            recording.file_size = size
            if duration is not None:
                recording.duration_seconds = round(duration, 2)
            recording.error_message = None
            await self._record_status(recording, S.COMPLETED, "recording completed")
            session.add(
                RecordingFile(
                    recording_id=recording_id,
                    path=str(target),
                    filename=target.name,
                    media_format="mp3",
                    size_bytes=size,
                    duration_seconds=duration,
                    validated=True,
                )
            )
            await self._add_event(session, recording_id, "completed", f"stored {target.name} ({size} bytes)")

        await self._publish(
            "recording.completed",
            recording_id,
            status=S.COMPLETED.value,
            file_size=size,
            duration_seconds=duration,
            filename=target.name,
        )
        logger.info("recording %s completed -> %s", recording_id, target)

    @staticmethod
    def _failure_reason(exit_code: int, probe_reason: str | None) -> str:
        detail = probe_reason or "no usable output produced"
        if exit_code == EXIT_NOT_LIVE:
            return "stream is not live (recorder exit code 2)"
        if exit_code == EXIT_FFMPEG_MISSING:
            return "ffmpeg not found on PATH (recorder exit code 3)"
        if exit_code == 0:
            return f"recorder exited cleanly but produced no usable output: {detail}"
        return f"recorder exited with code {exit_code}: {detail}"

    async def _fail_and_archive(self, recording_id: int, reason: str) -> None:
        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is None or recording.status in {s.value for s in TERMINAL_STATUSES}:
                return
            staging = Path(recording.staging_path) if recording.staging_path else None
            await self._record_status(recording, S.FAILED, reason, enforce=False)
            recording.error_message = reason
            if recording.ended_at is None:
                recording.ended_at = datetime.now(UTC)
            await self._add_event(session, recording_id, "failed", reason)
        if staging is not None:
            self.files.archive_failed(staging, recording_id)
        await self._publish("recording.failed", recording_id, status=S.FAILED.value, error=reason)
        logger.warning("recording %s failed: %s", recording_id, reason)

    # -- user actions -----------------------------------------------------
    async def stop_job(self, recording_id: int) -> Recording:
        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is None:
                raise NotFoundError(f"recording {recording_id} not found")
            current = S(recording.status)
            if current in TERMINAL_STATUSES:
                raise ConflictError(f"recording is already {current.value}")
            if current == S.QUEUED:
                raise ConflictError("recording has not started yet; cancel it instead")
            if current not in {S.STARTING, S.RECORDING, S.STOPPING}:
                raise ConflictError(f"recording cannot be stopped while {current.value}")
            await self._record_status(recording, S.STOPPING, "stop requested")
            await self._add_event(session, recording_id, "stop_requested", "user requested stop")
        await self._publish("recording.stopping", recording_id, status=S.STOPPING.value)

        key = f"recorder-{recording_id}"
        if self.pm.is_alive(key):
            await self.pm.terminate(key, timeout=self.settings.stop_timeout_seconds)
        return await self.get(recording_id)

    async def cancel_job(self, recording_id: int) -> Recording:
        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is None:
                raise NotFoundError(f"recording {recording_id} not found")
            if recording.status != S.QUEUED.value:
                raise ConflictError("only queued recordings can be cancelled; stop active ones instead")
            await self._record_status(recording, S.CANCELLED, "cancelled before start")
            await self._add_event(session, recording_id, "cancelled", "user cancelled queued job")
            await session.flush()
        await self._publish("recording.cancelled", recording_id, status=S.CANCELLED.value)
        await self._publish("queue.updated", recording_id)
        return recording

    async def retry_job(self, recording_id: int) -> Recording:
        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is None:
                raise NotFoundError(f"recording {recording_id} not found")
            if recording.status not in {S.FAILED.value, S.INTERRUPTED.value, S.CANCELLED.value}:
                raise ConflictError("only failed, interrupted or cancelled recordings can be retried")
            account_id = recording.account_id
        return await self.create_job(account_id, trigger="retry")

    async def set_priority(self, recording_id: int, priority: int) -> Recording:
        if priority < -100 or priority > 100:
            raise ValidationError("priority must be between -100 and 100")
        async with session_scope() as session:
            recording = await session.get(Recording, recording_id)
            if recording is None:
                raise NotFoundError(f"recording {recording_id} not found")
            if recording.status != S.QUEUED.value:
                raise ConflictError("priority can only be changed for queued recordings")
            recording.priority = priority
            await self._add_event(session, recording_id, "priority", f"priority set to {priority}")
            await session.flush()
        await self._publish("queue.updated", recording_id, priority=priority)
        return recording

    # -- lifecycle --------------------------------------------------------
    async def recover(self) -> None:
        """Reconcile persisted state after a backend restart."""
        async with session_scope() as session:
            stale = list(
                (
                    await session.execute(
                        select(Recording).where(Recording.status.in_([s.value for s in ACTIVE_STATUSES]))
                    )
                )
                .scalars()
                .all()
            )
        for recording in stale:
            username = None
            async with session_scope() as session:
                account = await session.get(Account, recording.account_id)
                username = account.username if account else f"account{recording.account_id}"
            staging = Path(recording.staging_path) if recording.staging_path else None
            valid = bool(staging and staging.is_file() and staging.stat().st_size >= MIN_MEDIA_BYTES)
            logger.info(
                "recovering recording %s (status=%s, staged_output=%s)",
                recording.id,
                recording.status,
                bool(valid),
            )
            async with session_scope() as session:
                rec = await session.get(Recording, recording.id)
                if rec is None:
                    continue
                await self._add_event(
                    session,
                    rec.id,
                    "recovered",
                    "backend restarted; reconciling interrupted recording",
                )
            if valid and staging is not None:
                async with session_scope() as session:
                    rec = await session.get(Recording, recording.id)
                    if rec is not None:
                        await self._record_status(rec, S.FINALIZING, "recovered after restart", enforce=False)
                await self._finalize(recording.id, username, staging, recording.exit_code or -1)
            else:
                async with session_scope() as session:
                    rec = await session.get(Recording, recording.id)
                    if rec is None:
                        continue
                    await self._record_status(
                        rec, S.INTERRUPTED, "interrupted by backend restart", enforce=False
                    )
                    rec.error_message = "interrupted by backend restart"
                    rec.ended_at = datetime.now(UTC)
                    await self._add_event(session, rec.id, "interrupted", "no valid output after restart")
                await self._publish("recording.interrupted", recording.id, status=S.INTERRUPTED.value)

    async def shutdown(self) -> None:
        for task in list(self._tasks.values()):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)
        self._tasks.clear()


recording_service: RecordingService | None = None
