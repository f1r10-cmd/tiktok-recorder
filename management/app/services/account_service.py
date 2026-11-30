"""Account management service."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.database.engine import session_scope
from app.database.models import ACTIVE_STATUSES, Account, Recording, RecordingStatus
from app.schemas.account import AccountCreate, AccountUpdate, normalize_username
from app.services.errors import ConflictError, DuplicateError, NotFoundError

logger = logging.getLogger(__name__)


@dataclass
class AccountState:
    state: str
    active_recording_id: int | None = None


class AccountService:
    async def list_accounts(
        self,
        *,
        search: str | None = None,
        enabled: bool | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> tuple[int, list[Account], dict[int, AccountState]]:
        async with session_scope() as session:
            stmt = select(Account)
            count_stmt = select(func.count(Account.id))
            if search:
                pattern = f"%{search.strip().lower()}%"
                stmt = stmt.where(func.lower(Account.username).like(pattern))
                count_stmt = count_stmt.where(func.lower(Account.username).like(pattern))
            if enabled is not None:
                stmt = stmt.where(Account.enabled.is_(enabled))
                count_stmt = count_stmt.where(Account.enabled.is_(enabled))
            stmt = stmt.order_by(Account.username.asc()).limit(limit).offset(offset)

            total = (await session.execute(count_stmt)).scalar_one()
            accounts = list((await session.execute(stmt)).scalars().all())
            states = await self._states_for(session, [a.id for a in accounts])
            return total, accounts, states

    async def _states_for(self, session, account_ids: list[int]) -> dict[int, AccountState]:
        if not account_ids:
            return {}
        active_values = [s.value for s in ACTIVE_STATUSES]
        stmt = (
            select(Recording.account_id, Recording.id, Recording.status)
            .where(Recording.account_id.in_(account_ids))
            .where(Recording.status.in_(active_values + [RecordingStatus.QUEUED.value]))
            .order_by(Recording.created_at.desc())
        )
        rows = (await session.execute(stmt)).all()
        states: dict[int, AccountState] = {}
        for account_id, recording_id, status in rows:
            current = states.get(account_id)
            if current is None:
                states[account_id] = AccountState(state=str(status).lower(), active_recording_id=recording_id)
            # Active takes precedence over queued.
            elif current.state in {"queued"} and status in active_values:
                states[account_id] = AccountState(state=str(status).lower(), active_recording_id=recording_id)
        return states

    async def get_account(self, account_id: int) -> Account:
        async with session_scope() as session:
            account = await session.get(Account, account_id)
            if account is None:
                raise NotFoundError(f"account {account_id} not found")
            return account

    async def get_state(self, account_id: int) -> AccountState:
        async with session_scope() as session:
            states = await self._states_for(session, [account_id])
            return states.get(account_id, AccountState("idle"))

    async def create_account(self, payload: AccountCreate) -> Account:
        async with session_scope() as session:
            existing = await session.scalar(
                select(Account).where(func.lower(Account.username) == payload.username.lower())
            )
            if existing is not None:
                raise DuplicateError(f"account '{payload.username}' already exists")
            account = Account(username=payload.username, enabled=payload.enabled, note=payload.note)
            session.add(account)
            try:
                await session.flush()
            except IntegrityError as exc:
                raise DuplicateError(f"account '{payload.username}' already exists") from exc
            await session.refresh(account)
            logger.info("created account id=%s username=%s", account.id, account.username)
            return account

    async def update_account(self, account_id: int, payload: AccountUpdate) -> Account:
        async with session_scope() as session:
            account = await session.get(Account, account_id)
            if account is None:
                raise NotFoundError(f"account {account_id} not found")
            if payload.username is not None and payload.username.lower() != account.username.lower():
                clash = await session.scalar(
                    select(Account).where(func.lower(Account.username) == payload.username.lower())
                )
                if clash is not None:
                    raise DuplicateError(f"account '{payload.username}' already exists")
                account.username = payload.username
            if payload.enabled is not None:
                account.enabled = payload.enabled
            if payload.note is not None:
                account.note = payload.note
            try:
                await session.flush()
            except IntegrityError as exc:
                raise DuplicateError("username already exists") from exc
            await session.refresh(account)
            return account

    async def delete_account(self, account_id: int) -> None:
        async with session_scope() as session:
            account = await session.get(Account, account_id)
            if account is None:
                raise NotFoundError(f"account {account_id} not found")
            recording_count = await session.scalar(
                select(func.count(Recording.id)).where(Recording.account_id == account_id)
            )
            if recording_count:
                raise ConflictError(
                    f"cannot delete account with {recording_count} recording(s); delete its recordings first"
                )
            await session.delete(account)

    async def bulk_import(self, usernames: list[str]) -> tuple[list[str], list[str], list[str]]:
        from app.schemas.account import USERNAME_RE

        imported: list[str] = []
        skipped: list[str] = []
        invalid: list[str] = []
        seen: set[str] = set()

        async with session_scope() as session:
            existing = {
                (u or "").lower() for u in (await session.execute(select(Account.username))).scalars().all()
            }
            for raw in usernames:
                cleaned = normalize_username(raw)
                if not cleaned or not USERNAME_RE.match(cleaned):
                    invalid.append(raw)
                    continue
                key = cleaned.lower()
                if key in existing or key in seen:
                    skipped.append(cleaned)
                    continue
                seen.add(key)
                session.add(Account(username=cleaned, enabled=True))
                imported.append(cleaned)
            if imported:
                await session.flush()
        logger.info(
            "bulk import: %d imported, %d skipped, %d invalid",
            len(imported),
            len(skipped),
            len(invalid),
        )
        return imported, skipped, invalid


account_service = AccountService()
