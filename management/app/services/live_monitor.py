"""Opt-in live monitor using the public status contract from f1r10-cmd/check."""
from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from sqlalchemy import select

from app.database.engine import session_scope
from app.database.models import Account
from app.services.errors import ConflictError

logger = logging.getLogger(__name__)
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr"}


class StatusParser(HTMLParser):
    """Read text only inside #main-content .hero-section .hero-meta."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.stack.append((tag, dict(attrs)))

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        stage = 0
        for tag, attrs in self.stack:
            if tag in {"script", "style", "template"}:
                return
            classes = (attrs.get("class") or "").split()
            if stage == 0 and attrs.get("id") == "main-content":
                stage = 1
            elif stage == 1 and "hero-section" in classes:
                stage = 2
            elif stage == 2 and "hero-meta" in classes:
                stage = 3
        if stage == 3:
            self.parts.append(data)


def parse_status(html: str) -> str:
    parser = StatusParser()
    parser.feed(html)
    value = " ".join(" ".join(parser.parts).upper().split())
    live = bool(re.search(r"\bLIVE NOW\b", value))
    offline = bool(re.search(r"\bOFFLINE\b", value))
    if live == offline:
        return "UNKNOWN"
    return "LIVE" if live else "OFFLINE"


@dataclass(frozen=True)
class Result:
    status: str
    error: str | None = None
    pause: float = 0


def retry_delay(value: str | None) -> float:
    if value:
        try:
            return max(60, int(value))
        except ValueError:
            try:
                return max(60, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                pass
    return 60


def check_live(username: str) -> Result:
    request = Request(
        "https://tik.tools/creator/@" + quote(username, safe=""),
        headers={"Accept": "text/html", "User-Agent": "TikTokLiveStatusMonitor/1.0"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            body = response.read(2_000_001)
            if len(body) > 2_000_000:
                return Result("UNKNOWN", "RESPONSE_TOO_LARGE")
            status = parse_status(body.decode("utf-8", "replace"))
            return Result(status, "STATUS_NOT_FOUND" if status == "UNKNOWN" else None)
    except HTTPError as exc:
        if exc.code == 429:
            return Result("UNKNOWN", "RATE_LIMITED", retry_delay(exc.headers.get("Retry-After")))
        if exc.code == 403:
            return Result("UNKNOWN", "ACCESS_FORBIDDEN", 300)
        return Result("UNKNOWN", f"HTTP_{exc.code}")
    except (URLError, TimeoutError, OSError):
        return Result("UNKNOWN", "NETWORK_ERROR")


class LiveMonitor:
    """One sequential checker. Recording jobs remain owned by RecordingService."""

    def __init__(self, settings, recordings, queue):
        self.settings = settings
        self.recordings = recordings
        self.queue = queue
        self.task = None
        self.due = {}
        self.results = {}
        self.next_allowed = 0.0

    async def start(self):
        if self.settings.monitor_enabled and self.task is None:
            self.task = asyncio.create_task(self.loop())
            logger.info("live monitor started")

    async def stop(self):
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None

    def view(self, account):
        if not self.settings.monitor_enabled or not account.enabled:
            return {"monitor_status": "disabled"}
        key = (account.id, account.username)
        result, checked = self.results.get(key, (None, None))
        due = self.due.get(key)
        next_at = None
        if due is not None:
            next_at = datetime.now(UTC) + timedelta(
                seconds=max(0, max(due, self.next_allowed) - time.monotonic())
            )
        return {
            "monitor_status": {"OFFLINE": "waiting", "LIVE": "live", "UNKNOWN": "unknown"}.get(
                result.status if result else None, "waiting"
            ),
            "monitor_checked_at": checked,
            "monitor_next_check_at": next_at,
            "monitor_error": result.error if result else None,
        }

    async def loop(self):
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("live monitor tick failed")
            await asyncio.sleep(2)

    async def tick(self):
        async with session_scope() as session:
            accounts = (await session.execute(
                select(Account.id, Account.username).where(Account.enabled.is_(True))
            )).all()
        now = time.monotonic()
        keys = {(account_id, username) for account_id, username in accounts}
        self.due = {key: value for key, value in self.due.items() if key in keys}
        self.results = {key: value for key, value in self.results.items() if key in keys}
        for key in sorted(keys):
            self.due.setdefault(key, now)
        if not self.due or now < self.next_allowed:
            return
        key = min(self.due, key=self.due.get)
        if self.due[key] > now:
            return
        account_id, username = key
        result = await asyncio.to_thread(check_live, username)
        self.next_allowed = time.monotonic() + max(5, result.pause)
        self.due[key] = time.monotonic() + random.uniform(60, 120)
        self.results[key] = (result, datetime.now(UTC))
        logger.info("live monitor @%s: %s %s", username, result.status, result.error or "")
        if result.status == "OFFLINE":
            await self.recordings.observe_offline(account_id, username)
        elif result.status == "LIVE":
            try:
                await self.recordings.create_job(account_id, trigger="monitor", expected_username=username)
                self.queue.wake()
            except ConflictError:
                # Already handled this live episode, or account changed/disabled.
                pass
