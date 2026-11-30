"""Party, member, invite, entry, rating and sync schemas."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.party import EntryKind, EntryStatus, MemberRole, SessionState
from app.services.catalog import SERVICES


def _check_services(value: list[str]) -> list[str]:
    out: list[str] = []
    for key in value:
        k = key.strip().lower()
        if k not in SERVICES:
            raise ValueError(f"Unknown service {key!r}; see GET /api/services")
        if k not in out:
            out.append(k)
    return out


def _check_plex_url(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    v = v.strip().rstrip("/")
    if not v.startswith(("http://", "https://")):
        raise ValueError("The Plex URL must start with http:// or https://")
    return v


def _check_service(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    if v.strip().lower() not in SERVICES:
        raise ValueError(f"Unknown service {v!r}; see GET /api/services")
    return v.strip().lower()


def _check_poster(v: str | None) -> str | None:
    if v and not v.startswith("https://"):
        raise ValueError("Poster URLs must start with https://")
    return v or None


def _check_tags(v: list[str]) -> list[str]:
    out: list[str] = []
    for t in v:
        t = t.strip()[:40]
        if t and t not in out:
            out.append(t)
    return out


# ------------------------------------------------------------------------ services


class ServiceRead(BaseModel):
    key: str
    label: str


# ------------------------------------------------------------------------- parties


class PartyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    services: list[str] = Field(default_factory=list, max_length=len(SERVICES))
    allow_series_ratings: bool = False
    countdown_seconds: int = Field(default=5, ge=3, le=30)
    plex_url: str | None = Field(default=None, max_length=500)
    plex_token: str | None = Field(default=None, max_length=200)

    @field_validator("services")
    @classmethod
    def _services(cls, v: list[str]) -> list[str]:
        return _check_services(v)

    @field_validator("plex_url")
    @classmethod
    def _plex_url(cls, v: str | None) -> str | None:
        return _check_plex_url(v)


class PartyUpdate(BaseModel):
    """Only the fields you send change. Send plex_token "" to forget the token."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    services: list[str] | None = Field(default=None, max_length=len(SERVICES))
    allow_series_ratings: bool | None = None
    countdown_seconds: int | None = Field(default=None, ge=3, le=30)
    plex_url: str | None = Field(default=None, max_length=500)
    plex_token: str | None = Field(default=None, max_length=200)

    @field_validator("services")
    @classmethod
    def _services(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _check_services(v)

    @field_validator("plex_url")
    @classmethod
    def _plex_url(cls, v: str | None) -> str | None:
        return _check_plex_url(v)


class MemberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    role: MemberRole
    # True when a signed-in account is behind this member (False: guest or placeholder).
    has_account: bool
    email: str | None = None
    expires_at: datetime | None = None


class PartySummary(BaseModel):
    id: uuid.UUID
    name: str
    services: list[str]
    member_count: int
    deck_count: int
    watched_count: int
    my_role: MemberRole


class PartyRead(BaseModel):
    id: uuid.UUID
    name: str
    services: list[str]
    allow_series_ratings: bool
    countdown_seconds: int
    plex_url: str | None
    plex_configured: bool
    # Plex comes from the server-wide default (set by an admin), not the party's own.
    plex_shared: bool = False
    # The caller can change settings, people and links: a leader, or an admin.
    can_manage: bool = False
    # The caller is an admin managing a party they aren't in (no seat to rate or sync).
    admin_view: bool = False
    me: MemberRead
    members: list[MemberRead]
    created_at: datetime


# ------------------------------------------------------------------------- members


class MemberAdd(BaseModel):
    """Add an existing account by email, or a placeholder (name only) that someone can
    claim later."""

    email: str | None = Field(default=None, max_length=320)
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    role: Literal["member", "leader"] = "member"


class MemberUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    role: Literal["member", "leader"] | None = None
    # Attach a placeholder to the account with this email (keeps its ratings).
    claim_email: str | None = Field(default=None, max_length=320)


# ------------------------------------------------------------------------- invites


class InviteCreate(BaseModel):
    role: Literal["guest", "member"] = "guest"
    label: str = Field(default="", max_length=80)
    expires_in_hours: int = Field(default=24, ge=1, le=24 * 90)
    max_uses: int | None = Field(default=None, ge=1, le=500)


class InviteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: MemberRole
    label: str
    prefix: str
    expires_at: datetime
    max_uses: int | None
    uses: int
    revoked: bool
    created_at: datetime


class InviteCreated(InviteRead):
    token: str
    url: str


class InvitePreview(BaseModel):
    party_name: str
    role: MemberRole
    valid: bool
    reason: str | None = None
    expires_at: datetime


class InviteAccept(BaseModel):
    """Guests pick the name the party sees. Member links use your signed-in account."""

    display_name: str | None = Field(default=None, min_length=1, max_length=80)


class GuestSession(BaseModel):
    access_token: str
    token_type: str = "bearer"
    party_id: uuid.UUID
    member: MemberRead
    expires_at: datetime


class JoinResult(BaseModel):
    party_id: uuid.UUID
    member: MemberRead


# ------------------------------------------------------------------------- entries


class EntryBase(BaseModel):
    kind: EntryKind
    title: str = Field(min_length=1, max_length=300)
    year: int | None = Field(default=None, ge=1870, le=2100)
    season: int | None = Field(default=None, ge=1, le=100)
    service: str | None = Field(default=None, max_length=40)
    tags: list[str] = Field(default_factory=list, max_length=20)
    runtime_minutes: int | None = Field(default=None, ge=1, le=1000)
    release_date: date | None = None
    notes: str = Field(default="", max_length=5000)
    poster_url: str | None = Field(default=None, max_length=500)
    tmdb_id: int | None = None
    plex_key: str | None = Field(default=None, max_length=64)

    @field_validator("service")
    @classmethod
    def _service(cls, v: str | None) -> str | None:
        return _check_service(v)

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        return _check_tags(v)

    @field_validator("poster_url")
    @classmethod
    def _poster(cls, v: str | None) -> str | None:
        return _check_poster(v)


class EntryCreate(EntryBase):
    status: EntryStatus = EntryStatus.deck
    watched_on: date | None = None


class EntryUpdate(BaseModel):
    """Only the fields you send change."""

    title: str | None = Field(default=None, min_length=1, max_length=300)
    year: int | None = Field(default=None, ge=1870, le=2100)
    season: int | None = Field(default=None, ge=1, le=100)
    status: EntryStatus | None = None
    service: str | None = Field(default=None, max_length=40)
    tags: list[str] | None = Field(default=None, max_length=20)
    runtime_minutes: int | None = Field(default=None, ge=1, le=1000)
    release_date: date | None = None
    watched_on: date | None = None
    notes: str | None = Field(default=None, max_length=5000)
    poster_url: str | None = Field(default=None, max_length=500)

    @field_validator("service")
    @classmethod
    def _service(cls, v: str | None) -> str | None:
        return _check_service(v)

    @field_validator("poster_url")
    @classmethod
    def _poster(cls, v: str | None) -> str | None:
        return _check_poster(v)

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _check_tags(v)


class RatingRead(BaseModel):
    member_id: uuid.UUID
    score: float


class EntryRead(BaseModel):
    id: uuid.UUID
    kind: EntryKind
    title: str
    year: int | None
    season: int | None
    status: EntryStatus
    service: str | None
    tags: list[str]
    runtime_minutes: int | None
    release_date: date | None
    watched_on: date | None
    notes: str
    poster_url: str | None
    tmdb_id: int | None
    plex_key: str | None
    added_by_id: uuid.UUID | None
    created_at: datetime
    ratings: list[RatingRead]
    # Mean of the ratings (null when nobody has rated it).
    average: float | None
    my_score: float | None
    votes: int
    voted: bool


class RatingSet(BaseModel):
    score: Decimal = Field(ge=0, le=10, decimal_places=1)


class VoteResult(BaseModel):
    votes: int
    voted: bool


# -------------------------------------------------------------------- random pick


class RandomRequest(BaseModel):
    # deck: pick from the deck. discover: something not on the deck and never watched
    # (from Plex and/or TMDB, filtered by the party's services).
    mode: Literal["deck", "discover"] = "deck"
    kind: Literal["any", "movie", "tv"] = "any"
    # deck mode: each upvote adds another ticket to the draw.
    weighted: bool = True


class Candidate(BaseModel):
    """A title from outside the party (Plex or TMDB)."""

    source: Literal["plex", "tmdb"]
    kind: EntryKind
    title: str
    year: int | None = None
    overview: str = ""
    poster_url: str | None = None
    service: str | None = None
    tmdb_id: int | None = None
    plex_key: str | None = None
    runtime_minutes: int | None = None


class RandomResult(BaseModel):
    mode: Literal["deck", "discover"]
    entry: EntryRead | None = None
    candidate: Candidate | None = None
    pool_size: int


class SearchResults(BaseModel):
    results: list[Candidate]
    sources: list[str]


class PlexStatus(BaseModel):
    ok: bool
    server_name: str | None = None
    libraries: list[str] = Field(default_factory=list)
    error: str | None = None


# --------------------------------------------------------------------------- sync


class SessionStart(BaseModel):
    entry_id: uuid.UUID | None = None
    # Start from a random "something new" pick: it's added to the deck first.
    candidate: Candidate | None = None


class Presence(BaseModel):
    ready: bool


class ParticipantRead(BaseModel):
    member_id: uuid.UUID
    display_name: str
    ready: bool
    active: bool


class SessionRead(BaseModel):
    id: uuid.UUID
    state: SessionState
    entry: EntryRead | None
    countdown_seconds: int
    play_at: datetime | None
    # The server's clock, so clients can line their countdowns up.
    server_now: datetime
    participants: list[ParticipantRead]
    created_at: datetime


class SessionFinish(BaseModel):
    # Move the entry from the deck to watched (then everyone can rate it).
    mark_watched: bool = True


# ------------------------------------------------------------------------- import


class ImportRater(BaseModel):
    column: str
    name: str
    # The member this column's scores go to (null: a new placeholder named `name`).
    member_id: uuid.UUID | None = None


class ImportSummary(BaseModel):
    dry_run: bool
    rows: int
    created: int
    updated: int
    skipped: int
    by_status: dict[str, int]
    raters: list[ImportRater]
    placeholders_created: list[str]
    warnings: list[str]


class NotionApiImport(BaseModel):
    database_id: str = Field(min_length=32, max_length=200)
    dry_run: bool = False
    # Rater column -> member id; columns not listed match a member by name or get a
    # placeholder.
    raters: dict[str, uuid.UUID] = Field(default_factory=dict)
