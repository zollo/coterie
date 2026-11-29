"""Sync: get everyone to press play at the same moment.

A watch session starts in the lobby. Whoever opens the Sync page joins it and keeps a
heartbeat going (POST .../presence every couple of seconds, carrying their ready flag).
When every active participant is ready, the session moves to `countdown` with `play_at`
set `countdown_seconds` ahead; if anyone un-readies (or a new person shows up) before
then, it drops back to the lobby. At `play_at` it becomes `playing`, and each client
tells its viewer to hit play. Responses carry the server's clock so clients can line
their countdowns up regardless of their own clock.

All state lives in the database and is re-evaluated on every read and heartbeat, so
any number of backend replicas can serve it (no sockets, no sticky sessions).
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, Invalid, NotFound
from app.models.party import (
    Entry,
    EntryStatus,
    Party,
    PartyMember,
    SessionParticipant,
    SessionState,
    WatchSession,
)
from app.schemas.party import ParticipantRead, SessionRead
from app.services.entry_service import entry_read

# A participant without a heartbeat for this long no longer counts toward "everyone".
ACTIVE_SECONDS = 12
# Sessions older than this are forgotten (nobody finished or cancelled them).
STALE_AFTER = timedelta(hours=12)
OPEN_STATES = (SessionState.lobby, SessionState.countdown, SessionState.playing)


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def _active(p: SessionParticipant, now: datetime) -> bool:
    return (now - _aware(p.last_seen_at)).total_seconds() <= ACTIVE_SECONDS


def evaluate(session: WatchSession, now: datetime) -> bool:
    """Advance the state machine. Returns True when something changed."""
    active = [p for p in session.participants if _active(p, now)]
    all_ready = bool(active) and all(p.ready for p in active)
    if session.state == SessionState.lobby and all_ready:
        session.state = SessionState.countdown
        session.play_at = now + timedelta(seconds=session.countdown_seconds)
        return True
    if session.state == SessionState.countdown:
        if not all_ready:
            session.state = SessionState.lobby
            session.play_at = None
            return True
        if now >= _aware(session.play_at):
            session.state = SessionState.playing
            return True
    return False


async def session_read(
    db: AsyncSession, session: WatchSession, me: PartyMember | None
) -> SessionRead:
    now = _now()
    names: dict[uuid.UUID, str] = {}
    ids = [p.member_id for p in session.participants]
    if ids:
        result = await db.execute(
            select(PartyMember.id, PartyMember.display_name).where(PartyMember.id.in_(ids))
        )
        names = dict(result.all())
    entry = session.entry
    return SessionRead(
        id=session.id,
        state=session.state,
        entry=entry_read(entry, me) if entry is not None else None,
        countdown_seconds=session.countdown_seconds,
        play_at=_aware(session.play_at),
        server_now=now,
        participants=[
            ParticipantRead(
                member_id=p.member_id,
                display_name=names.get(p.member_id, "Someone"),
                ready=p.ready,
                active=_active(p, now),
            )
            for p in sorted(session.participants, key=lambda p: names.get(p.member_id, ""))
        ],
        created_at=session.created_at,
    )


async def current_session(db: AsyncSession, party: Party) -> WatchSession | None:
    result = await db.execute(
        select(WatchSession)
        .where(
            WatchSession.party_id == party.id,
            WatchSession.state.in_(OPEN_STATES),
            WatchSession.created_at >= _now() - STALE_AFTER,
        )
        .order_by(WatchSession.created_at.desc())
        .limit(1)
    )
    session = result.scalar_one_or_none()
    if session is not None and evaluate(session, _now()):
        await db.commit()
        await db.refresh(session)
    return session


async def _locked(db: AsyncSession, party: Party, session_id: uuid.UUID) -> WatchSession:
    result = await db.execute(
        select(WatchSession).where(WatchSession.id == session_id).with_for_update()
    )
    session = result.scalar_one_or_none()
    if session is None or session.party_id != party.id:
        raise NotFound("Sync session not found")
    return session


async def start_session(
    db: AsyncSession, party: Party, member: PartyMember, entry: Entry
) -> WatchSession:
    current = await current_session(db, party)
    if current is not None:
        if current.state != SessionState.playing:
            raise Conflict("A sync is already open; join it, or cancel it first")
        current.state = SessionState.finished
    if entry.status == EntryStatus.abandoned:
        raise Invalid("That one was abandoned. Put it back on the deck first")
    session = WatchSession(
        party_id=party.id,
        entry_id=entry.id,
        countdown_seconds=party.countdown_seconds,
        created_by_id=member.id,
    )
    session.participants.append(
        SessionParticipant(member_id=member.id, ready=False, last_seen_at=_now())
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


async def get_session(db: AsyncSession, party: Party, session_id: uuid.UUID) -> WatchSession:
    session = await db.get(WatchSession, session_id)
    if session is None or session.party_id != party.id:
        raise NotFound("Sync session not found")
    if session.state in OPEN_STATES and evaluate(session, _now()):
        await db.commit()
        await db.refresh(session)
    return session


async def presence(
    db: AsyncSession, party: Party, session_id: uuid.UUID, member: PartyMember, ready: bool
) -> WatchSession:
    session = await _locked(db, party, session_id)
    now = _now()
    if session.state in (SessionState.lobby, SessionState.countdown):
        p = next((p for p in session.participants if p.member_id == member.id), None)
        if p is None:
            session.participants.append(
                SessionParticipant(member_id=member.id, ready=ready, last_seen_at=now)
            )
        else:
            p.ready = ready
            p.last_seen_at = now
        await db.flush()
        evaluate(session, now)
    elif session.state == SessionState.playing:
        p = next((p for p in session.participants if p.member_id == member.id), None)
        if p is not None:
            p.last_seen_at = now
    await db.commit()
    await db.refresh(session)
    return session


async def leave(
    db: AsyncSession, party: Party, session_id: uuid.UUID, member: PartyMember
) -> WatchSession:
    session = await _locked(db, party, session_id)
    p = next((p for p in session.participants if p.member_id == member.id), None)
    if p is not None and session.state != SessionState.playing:
        session.participants.remove(p)
        await db.flush()
        evaluate(session, _now())
    await db.commit()
    await db.refresh(session)
    return session


async def reset(db: AsyncSession, party: Party, session_id: uuid.UUID) -> WatchSession:
    """Back to the lobby with nobody ready (e.g. to sync again after a pause)."""
    session = await _locked(db, party, session_id)
    if session.state not in OPEN_STATES:
        raise Invalid("This sync is over; start a new one")
    session.state = SessionState.lobby
    session.play_at = None
    for p in session.participants:
        p.ready = False
    await db.commit()
    await db.refresh(session)
    return session


async def finish(
    db: AsyncSession, party: Party, session_id: uuid.UUID, mark_watched: bool
) -> WatchSession:
    session = await _locked(db, party, session_id)
    if session.state not in OPEN_STATES:
        raise Invalid("This sync is already over")
    session.state = SessionState.finished
    if mark_watched and session.entry is not None:
        entry = session.entry
        entry.status = EntryStatus.watched
        entry.watched_on = _now().date()
        entry.votes.clear()
    await db.commit()
    await db.refresh(session)
    return session


async def cancel(db: AsyncSession, party: Party, session_id: uuid.UUID) -> WatchSession:
    session = await _locked(db, party, session_id)
    if session.state in OPEN_STATES:
        session.state = SessionState.cancelled
    await db.commit()
    await db.refresh(session)
    return session
