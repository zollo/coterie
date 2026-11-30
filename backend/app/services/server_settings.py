"""Server-wide settings: environment defaults, overridden from the admin dashboard.

Each setting below has an environment variable (config.Settings). An admin can save a
value in the dashboard (the single `server_settings` row); that value wins, and clearing
it falls back to the environment again. Party-level Plex still beats the server-wide one.

`refresh` runs as a dependency on every API route that might read a setting: it loads the
row from the request's own session and puts the effective values in a context variable,
so every replica sees a change on the next request and integrations can read them
synchronously with `current()`. Outside a request (CLI, tests), `current()` is the
environment alone.
"""
from __future__ import annotations

import contextvars
from dataclasses import dataclass, fields

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import decrypt_secret, encrypt_secret
from app.db import get_db
from app.models.server_settings import ServerSettings
from app.models.user import User
from app.schemas.admin import ServerSettingsRead, ServerSettingsUpdate, SettingRead

ROW_ID = 1
# Settings stored encrypted (column `<name>_enc`); the rest are stored as is.
SECRETS = ("tmdb_api_key", "notion_token", "plex_token")


@dataclass(frozen=True)
class Effective:
    allow_registration: bool
    max_guest_link_hours: int
    tmdb_api_key: str
    tmdb_region: str
    notion_token: str
    plex_url: str
    plex_token: str


def from_env() -> Effective:
    return Effective(
        allow_registration=settings.allow_registration,
        max_guest_link_hours=settings.max_guest_link_hours,
        tmdb_api_key=settings.tmdb_api_key.strip(),
        tmdb_region=(settings.tmdb_region.strip() or "US").upper(),
        notion_token=settings.notion_token.strip(),
        plex_url=settings.plex_url.strip().rstrip("/"),
        plex_token=settings.plex_token.strip(),
    )


_current: contextvars.ContextVar[Effective | None] = contextvars.ContextVar(
    "coterie_server_settings", default=None
)


def current() -> Effective:
    """The settings in effect for this request (the environment outside one)."""
    return _current.get() or from_env()


def _stored(row: ServerSettings | None, name: str) -> bool | int | str | None:
    """The dashboard value for `name`, decrypted; None when not set there."""
    if row is None:
        return None
    if name in SECRETS:
        return decrypt_secret(getattr(row, f"{name}_enc")) or None
    return getattr(row, name)


def effective(row: ServerSettings | None) -> Effective:
    env = from_env()
    values = {}
    for f in fields(Effective):
        stored = _stored(row, f.name)
        values[f.name] = getattr(env, f.name) if stored is None else stored
    return Effective(**values)


async def get_row(db: AsyncSession) -> ServerSettings | None:
    return await db.get(ServerSettings, ROW_ID)


async def refresh(db: AsyncSession = Depends(get_db)) -> Effective:
    """Router dependency: load the effective settings for this request."""
    value = effective(await get_row(db))
    _current.set(value)
    return value


def _setting(row: ServerSettings | None, name: str) -> SettingRead:
    env_value = getattr(from_env(), name)
    stored = _stored(row, name)
    value = env_value if stored is None else stored
    secret = name in SECRETS
    is_set = value is not None and value != ""
    return SettingRead(
        value=None if secret else value,
        is_set=is_set,
        source="dashboard" if stored is not None else ("environment" if is_set else "unset"),
        secret=secret,
        env_value=None if secret else env_value,
        env_is_set=env_value is not None and env_value != "",
    )


async def read(db: AsyncSession) -> ServerSettingsRead:
    row = await get_row(db)
    updated_by = await db.get(User, row.updated_by_id) if row and row.updated_by_id else None
    return ServerSettingsRead(
        **{f.name: _setting(row, f.name) for f in fields(Effective)},
        updated_at=row.updated_at if row else None,
        updated_by=updated_by.email if updated_by else None,
    )


async def update(db: AsyncSession, user: User, payload: ServerSettingsUpdate) -> ServerSettingsRead:
    data = payload.model_dump(exclude_unset=True)
    row = await get_row(db)
    if row is None:
        row = ServerSettings(id=ROW_ID)
        db.add(row)
    for name, value in data.items():
        if isinstance(value, str):
            value = value.strip() or None
        if name in SECRETS:
            setattr(row, f"{name}_enc", encrypt_secret(value) if value else None)
        else:
            setattr(row, name, value)
    row.updated_by_id = user.id
    await db.commit()
    await db.refresh(row)
    _current.set(effective(row))
    return await read(db)
