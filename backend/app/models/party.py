"""Parties and everything that belongs to one.

A party is a group that watches together. Everything a party tracks hangs off it:

* `party_members`: who is in it. A member is a signed-in user, a temporary guest
  (joined through a magic link, no account), or a placeholder (a name only, e.g.
  a rater brought in by the Notion import, until a real user claims it).
* `entries`: a movie, a TV season, or (when the party allows it) a whole series,
  in one of three states: on the deck (queued), watched, or abandoned.
* `ratings`: one 0-10 score per member per entry.
* `deck_votes`: upvotes on deck entries.
* `invite_links`: magic links for guests or new members.
* `watch_sessions` + `session_participants`: the Sync ready check and countdown.
"""
from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.base import JSONType, TimestampMixin, UUIDMixin, str_enum

if TYPE_CHECKING:
    from app.models.user import User


class MemberRole(enum.StrEnum):
    leader = "leader"
    member = "member"
    guest = "guest"


class EntryKind(enum.StrEnum):
    movie = "movie"
    tv = "tv"


class EntryStatus(enum.StrEnum):
    deck = "deck"
    watched = "watched"
    abandoned = "abandoned"


class SessionState(enum.StrEnum):
    lobby = "lobby"
    countdown = "countdown"
    playing = "playing"
    finished = "finished"
    cancelled = "cancelled"


class Party(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "parties"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    leader_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    # Streaming services the party can watch on (keys of services.SERVICES).
    services: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    # TV is ranked by season unless this is on (then a whole series can be ranked too).
    allow_series_ratings: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    countdown_seconds: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    # Custom Plex integration: the server's base URL and an X-Plex-Token (encrypted).
    plex_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    plex_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)

    leader: Mapped["User | None"] = relationship()
    members: Mapped[list["PartyMember"]] = relationship(
        back_populates="party", cascade="all, delete-orphan", passive_deletes=True
    )


class PartyMember(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "party_members"
    __table_args__ = (UniqueConstraint("party_id", "user_id", name="uq_party_members_user"),)

    party_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("parties.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # Null for guests and placeholders.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[MemberRole] = mapped_column(
        str_enum(MemberRole, "member_role"), nullable=False, default=MemberRole.member
    )
    # Guests only: access ends here (from the magic link they came through).
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invite_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("invite_links.id", ondelete="SET NULL"), nullable=True
    )

    party: Mapped[Party] = relationship(back_populates="members")
    user: Mapped["User | None"] = relationship()


class InviteLink(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "invite_links"

    party_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("parties.id", ondelete="CASCADE"), index=True, nullable=False
    )
    # guest: no account, rankings + sync only. member: signs in, then joins.
    role: Mapped[MemberRole] = mapped_column(
        str_enum(MemberRole, "invite_role"), nullable=False, default=MemberRole.guest
    )
    label: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    # SHA-256 of the token in the link; the link itself is shown once.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    max_uses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    uses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class Entry(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "entries"
    __table_args__ = (
        UniqueConstraint("party_id", "external_id", name="uq_entries_external"),
        Index("ix_entries_party_status", "party_id", "status"),
    )

    party_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("parties.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[EntryKind] = mapped_column(str_enum(EntryKind, "entry_kind"), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # TV: the season this entry ranks (null = the whole series, if the party allows it).
    season: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[EntryStatus] = mapped_column(
        str_enum(EntryStatus, "entry_status"), nullable=False, default=EntryStatus.deck
    )
    service: Mapped[str | None] = mapped_column(String(40), nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    runtime_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    release_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    watched_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    poster_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    tmdb_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    plex_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Where an imported entry came from (e.g. a Notion page id), for idempotent re-imports.
    external_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    added_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("party_members.id", ondelete="SET NULL"), nullable=True
    )

    ratings: Mapped[list["Rating"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, lazy="selectin"
    )
    votes: Mapped[list["DeckVote"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, lazy="selectin"
    )


class Rating(Base):
    __tablename__ = "ratings"

    entry_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("party_members.id", ondelete="CASCADE"), primary_key=True
    )
    # 0 = didn't watch / fell asleep, 10 = greatest of all time; one decimal place.
    score: Mapped[Decimal] = mapped_column(Numeric(3, 1), nullable=False)


class DeckVote(Base):
    __tablename__ = "deck_votes"

    entry_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("party_members.id", ondelete="CASCADE"), primary_key=True
    )


class WatchSession(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "watch_sessions"

    party_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("parties.id", ondelete="CASCADE"), index=True, nullable=False
    )
    entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("entries.id", ondelete="SET NULL"), nullable=True
    )
    state: Mapped[SessionState] = mapped_column(
        str_enum(SessionState, "session_state"), nullable=False, default=SessionState.lobby
    )
    countdown_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    # When everyone should press play (set when the countdown starts).
    play_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("party_members.id", ondelete="SET NULL"), nullable=True
    )

    entry: Mapped["Entry | None"] = relationship(lazy="selectin")
    participants: Mapped[list["SessionParticipant"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, lazy="selectin"
    )


class SessionParticipant(Base):
    __tablename__ = "session_participants"

    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("watch_sessions.id", ondelete="CASCADE"), primary_key=True
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("party_members.id", ondelete="CASCADE"), primary_key=True
    )
    ready: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
