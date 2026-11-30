"""Cross-platform child process management (Windows-first, Linux/Docker ready).

Responsibilities:
* start recorder/ffmpeg processes safely (argument arrays, never a shell);
* capture stdout+stderr into a per-job log file;
* track PIDs and exit codes;
* terminate a process and its children (graceful request, then forced tree kill);
* clean up on application shutdown so no orphan processes remain.

Termination strategy per platform:

* Windows - ``taskkill /PID <pid> /T [/F]`` kills the whole process tree, backed
  by a kill-on-close Job Object (see :mod:`app.services.winjob`).
* POSIX   - children are started in their own session/process group
  (``start_new_session=True``) and the group is signalled with ``SIGTERM`` and
  then ``SIGKILL``, so recorder *and* ffmpeg grandchildren are reaped.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from app.services.winjob import JobObject

logger = logging.getLogger(__name__)

_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_NO_WINDOW = 0x08000000


@dataclass
class RunningProcess:
    key: str
    pid: int
    process: asyncio.subprocess.Process
    argv: list[str]
    log_path: Path
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    stopped: bool = False

    @property
    def returncode(self) -> int | None:
        return self.process.returncode


class ProcessManager:
    """Owns every child process started by the management backend."""

    def __init__(self) -> None:
        self._running: dict[str, RunningProcess] = {}
        self._job = JobObject()
        self._log_handles: dict[str, object] = {}

    # -- lifecycle --------------------------------------------------------
    @property
    def active_count(self) -> int:
        return sum(1 for p in self._running.values() if p.process.returncode is None)

    def get(self, key: str) -> RunningProcess | None:
        return self._running.get(key)

    def is_alive(self, key: str) -> bool:
        proc = self._running.get(key)
        return proc is not None and proc.process.returncode is None

    def active_pids(self) -> list[int]:
        return [p.pid for p in self._running.values() if p.process.returncode is None]

    async def spawn(
        self,
        key: str,
        argv: list[str],
        cwd: Path,
        env: dict[str, str],
        log_path: Path,
    ) -> RunningProcess:
        if key in self._running:
            raise RuntimeError(f"process key already in use: {key}")

        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_handle = open(log_path, "ab", buffering=0)

        # Windows: new process group + no console window (tree kill via taskkill).
        # POSIX: new session so the recorder + ffmpeg tree shares one process
        # group that can be signalled as a unit.
        creationflags = 0
        start_new_session = False
        if sys.platform == "win32":
            creationflags = _CREATE_NEW_PROCESS_GROUP
        else:
            start_new_session = True

        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                cwd=str(cwd),
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=log_handle,
                stderr=asyncio.subprocess.STDOUT,
                creationflags=creationflags,
                start_new_session=start_new_session,
            )
        except FileNotFoundError as exc:
            log_handle.close()
            raise ProcessStartError(f"executable not found: {argv[0]}") from exc
        except OSError as exc:
            log_handle.close()
            raise ProcessStartError(f"failed to start process: {exc}") from exc

        running = RunningProcess(key=key, pid=process.pid, process=process, argv=argv, log_path=log_path)
        self._running[key] = running
        self._log_handles[key] = log_handle
        self._job.assign(process.pid)
        logger.info("started process key=%s pid=%s argv=%s", key, process.pid, argv)
        return running

    async def wait(self, key: str) -> int:
        running = self._running.get(key)
        if running is None:
            raise KeyError(key)
        code = await running.process.wait()
        self._close_log(key)
        return code if code is not None else -1

    async def terminate(self, key: str, timeout: float, grace_period: float = 12.0) -> int | None:
        """Stop a process and its children.

        Strategy: issue a graceful request (non-forced ``taskkill`` on Windows,
        ``SIGTERM`` to the process group on POSIX) for ``grace_period`` seconds,
        then force-kill the whole tree (``taskkill /F`` / ``SIGKILL``). The
        recorder writes a fragmented MP4 that remains playable after an abrupt
        stop, so forced termination does not corrupt otherwise-valid output.
        """
        running = self._running.get(key)
        if running is None:
            return None
        if running.process.returncode is not None:
            return running.process.returncode

        running.stopped = True
        pid = running.pid

        if sys.platform == "win32":
            try:
                running.process.send_signal(signal.CTRL_BREAK_EVENT)
            except (ProcessLookupError, OSError, ValueError) as exc:
                logger.warning("CTRL_BREAK_EVENT failed for pid=%s: %s", pid, exc)
                await self._taskkill(pid, force=False)
        else:
            await self._taskkill(pid, force=False)

        try:
            await asyncio.wait_for(running.process.wait(), timeout=grace_period)
            self._close_log(key)
            return running.process.returncode
        except TimeoutError:
            logger.info("graceful stop timed out for key=%s pid=%s; forcing", key, pid)

        await self._taskkill(pid, force=True)
        if running.process.returncode is None:
            try:
                await asyncio.wait_for(running.process.wait(), timeout=timeout)
            except TimeoutError:
                logger.warning("process pid=%s did not exit after force kill", pid)
        self._close_log(key)
        return running.process.returncode

    async def _taskkill(self, pid: int, force: bool) -> None:
        if sys.platform != "win32":
            self._signal_posix(pid, force)
            return
        args = ["taskkill", "/PID", str(pid), "/T"]
        if force:
            args.append("/F")
        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                creationflags=_CREATE_NO_WINDOW,
            )
            await proc.wait()
        except FileNotFoundError:  # pragma: no cover - taskkill should exist on Windows
            logger.warning("taskkill not available; falling back to terminate()")
            running = self._running.get(str(pid))
            if running is not None:
                try:
                    running.process.terminate()
                except ProcessLookupError:
                    pass

    @staticmethod
    def _signal_posix(pid: int, force: bool) -> None:
        """Signal a child's whole process group (recorder + node + ffmpeg).

        Children are spawned with ``start_new_session=True``, so each one leads
        its own process group and signalling that group reaps the ffmpeg
        grandchild instead of orphaning it. Falls back to signalling the single
        process when the group cannot be used (or would be our own group).
        """
        sig = signal.SIGKILL if force else signal.SIGTERM
        try:
            pgid: int | None = os.getpgid(pid)
        except (ProcessLookupError, PermissionError, OSError):
            pgid = None
        if pgid is not None:
            try:
                if pgid != os.getpgid(0):
                    os.killpg(pgid, sig)
                    return
            except (ProcessLookupError, PermissionError, OSError):
                pass
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            pass

    async def shutdown(self) -> None:
        """Terminate every managed process. Called on application shutdown."""
        keys = list(self._running.keys())
        if not keys:
            return
        logger.info("shutting down %d child process(es)", len(keys))
        await asyncio.gather(
            *(self.terminate(key, timeout=10.0, grace_period=1.0) for key in keys),
            return_exceptions=True,
        )
        self._running.clear()
        for key in keys:
            self._close_log(key)

    def _close_log(self, key: str) -> None:
        handle = self._log_handles.pop(key, None)
        if handle is not None:
            try:
                handle.close()  # type: ignore[attr-defined]
            except Exception:  # pragma: no cover - defensive
                pass

    # -- environment helper ----------------------------------------------
    @staticmethod
    def build_env(extra: dict[str, str] | None = None) -> dict[str, str]:
        env = dict(os.environ)
        env.setdefault("PYTHONIOENCODING", "utf-8")
        env["NO_COLOR"] = "1"
        if extra:
            env.update({k: v for k, v in extra.items() if v})
        return env


class ProcessStartError(RuntimeError):
    """Raised when a child process cannot be started."""


def run_command_sync(argv: list[str], timeout: float = 15.0) -> subprocess.CompletedProcess[bytes]:
    """Synchronously run a short command (used for capability probes)."""
    return subprocess.run(  # noqa: S603 - argument list, no shell
        argv,
        capture_output=True,
        timeout=timeout,
        check=False,
        creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
