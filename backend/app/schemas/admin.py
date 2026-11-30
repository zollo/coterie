"""Admin dashboard schemas: users, server settings, statistics."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.party import MemberRole
from app.schemas.user import UserRead

# ------------------------------------------------------------------------- users


class AdminUserRead(UserRead):
    party_count: int = 0
    # The email is in ADMIN_EMAILS or is COTERIE_ADMIN_EMAIL: the admin role comes back
    # on their next sign-in even if it's taken away here.
    admin_from_env: bool = False


class AdminUserPage(BaseModel):
    items: list[AdminUserRead]
    total: int


class AdminUserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=255)
    is_admin: bool = False


class AdminUserUpdate(BaseModel):
    email: EmailStr | None = None
    display_name: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    is_active: bool | None = None
    is_admin: bool | None = None


# --------------------------------------------------------------------- parties


class AdminPartyRead(BaseModel):
    id: uuid.UUID
    name: str
    leader_name: str | None
    leader_email: str | None
    member_count: int
    deck_count: int
    watched_count: int
    plex_configured: bool
    created_at: datetime


# -------------------------------------------------------------------- settings

Source = Literal["dashboard", "environment", "unset"]


class SettingRead(BaseModel):
    """One server setting: what's in effect and where it comes from. Secrets never
    leave the server; `value` is null for them and `is_set` says whether one exists."""

    value: bool | int | str | None
    is_set: bool
    source: Source
    secret: bool = False
    # What the environment provides, i.e. what clearing the dashboard value falls back to.
    env_value: bool | int | str | None
    env_is_set: bool


class ServerSettingsRead(BaseModel):
    allow_registration: SettingRead
    max_guest_link_hours: SettingRead
    tmdb_api_key: SettingRead
    tmdb_region: SettingRead
    notion_token: SettingRead
    plex_url: SettingRead
    plex_token: SettingRead
    updated_at: datetime | None
    updated_by: str | None


class ServerSettingsUpdate(BaseModel):
    """Only the fields you send change. Send null (or "" for text) to drop the dashboard
    value and go back to the environment's."""

    allow_registration: bool | None = None
    max_guest_link_hours: int | None = Field(default=None, ge=1, le=24 * 365)
    tmdb_api_key: str | None = Field(default=None, max_length=500)
    tmdb_region: str | None = Field(default=None, max_length=2)
    notion_token: str | None = Field(default=None, max_length=500)
    plex_url: str | None = Field(default=None, max_length=500)
    plex_token: str | None = Field(default=None, max_length=500)

    @field_validator("tmdb_region")
    @classmethod
    def _region(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip().upper()
        if len(v) != 2 or not v.isalpha():
            raise ValueError("A two-letter country code, like US or GB")
        return v

    @field_validator("plex_url")
    @classmethod
    def _plex_url(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip().rstrip("/")
        if not v.startswith(("http://", "https://")):
            raise ValueError("The Plex URL starts with http:// or https://")
        return v


class IntegrationCheck(BaseModel):
    ok: bool
    detail: str


# ------------------------------------------------------------------- statistics


class CountByDay(BaseModel):
    day: str
    count: int


class TopParty(BaseModel):
    id: uuid.UUID
    name: str
    watched_count: int
    member_count: int


class AdminStats(BaseModel):
    users: int
    active_users: int
    admins: int
    new_users_30d: int
    parties: int
    members: int
    placeholders: int
    active_guests: int
    entries: int
    deck: int
    watched: int
    abandoned: int
    ratings: int
    votes: int
    syncs: int
    syncs_30d: int
    active_invites: int
    api_keys: int
    roles: dict[MemberRole, int]
    signups_by_day: list[CountByDay]
    top_parties: list[TopParty]
