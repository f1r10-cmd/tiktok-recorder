"""Linux process group management for recorder and FFmpeg children."""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

logger = logging.getLogger(__name__)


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

        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                cwd=str(cwd),
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=log_handle,
                stderr=asyncio.subprocess.STDOUT,
                start_new_session=True,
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
        """Signal the Linux process group, then force-kill if needed."""
        running = self._running.get(key)
        if running is None:
            return None
        if running.process.returncode is not None:
            return running.process.returncode

        running.stopped = True
        pid = running.pid

        self._signal_posix(pid, force=False)

        try:
            await asyncio.wait_for(running.process.wait(), timeout=grace_period)
            self._close_log(key)
            return running.process.returncode
        except TimeoutError:
            logger.info("graceful stop timed out for key=%s pid=%s; forcing", key, pid)

        self._signal_posix(pid, force=True)
        if running.process.returncode is None:
            try:
                await asyncio.wait_for(running.process.wait(), timeout=timeout)
            except TimeoutError:
                logger.warning("process pid=%s did not exit after force kill", pid)
        self._close_log(key)
        return running.process.returncode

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
    )
