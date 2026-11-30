"""Sync: the ready check and countdown for pressing play together."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_actor
from app.core.errors import Invalid
from app.db import get_db
from app.schemas.party import Presence, SessionFinish, SessionRead, SessionStart
from app.services import entry_service, party_service, sync_service
from app.services.party_service import Actor

router = APIRouter(prefix="/parties/{party_id}/sessions", tags=["sync"])


@router.get("/current", response_model=SessionRead | None, operation_id="current_sync")
async def current_sync(
    party_id: uuid.UUID, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
) -> SessionRead | None:
    """The party's open sync session, or null."""
    party, me = await party_service.membership(db, party_id, actor)
    session = await sync_service.current_session(db, party)
    return await sync_service.session_read(db, session, me) if session else None


@router.post(
    "",
    response_model=SessionRead,
    status_code=status.HTTP_201_CREATED,
    operation_id="start_sync",
)
async def start_sync(
    party_id: uuid.UUID,
    payload: SessionStart,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> SessionRead:
    """Open a sync for a title (entry_id, or a discover candidate that's put on the deck
    first). Members then mark themselves ready; when everyone is, the countdown starts."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    party_service.require_seat(me)
    if payload.entry_id is not None:
        entry = await entry_service.get_entry(db, party, payload.entry_id)
    elif payload.candidate is not None:
        entry = await entry_service.entry_from_candidate(db, party, me, payload.candidate)
    else:
        raise Invalid("Say what you're watching: entry_id or candidate")
    session = await sync_service.start_session(db, party, me, entry)
    return await sync_service.session_read(db, session, me)


@router.get("/{session_id}", response_model=SessionRead, operation_id="get_sync")
async def get_sync(
    party_id: uuid.UUID,
    session_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> SessionRead:
    """A sync session's state, participants and (during the countdown) when to press play."""
    party, me = await party_service.membership(db, party_id, actor)
    session = await sync_service.get_session(db, party, session_id)
    return await sync_service.session_read(db, session, me)


@router.post("/{session_id}/presence", response_model=SessionRead, operation_id="sync_presence")
async def sync_presence(
    party_id: uuid.UUID,
    session_id: uuid.UUID,
    payload: Presence,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> SessionRead:
    """Join a sync and say whether you're ready. Clients repeat this every few seconds as
    a heartbeat; people who stop are left out of the ready check."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_seat(me)
    session = await sync_service.presence(db, party, session_id, me, payload.ready)
    return await sync_service.session_read(db, session, me)


@router.post("/{session_id}/leave", response_model=SessionRead, operation_id="leave_sync")
async def leave_sync(
    party_id: uuid.UUID,
    session_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> SessionRead:
    """Step out of a sync's ready check."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_seat(me)
    session = await sync_service.leave(db, party, session_id, me)
    return await sync_service.session_read(db, session, me)


@router.post("/{session_id}/reset", response_model=SessionRead, operation_id="reset_sync")
async def reset_sync(
    party_id: uuid.UUID,
    session_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> SessionRead:
    """Back to the lobby with nobody ready, e.g. to sync again after a pause."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    session = await sync_service.reset(db, party, session_id)
    return await sync_service.session_read(db, session, me)


@router.post("/{session_id}/finish", response_model=SessionRead, operation_id="finish_sync")
async def finish_sync(
    party_id: uuid.UUID,
    session_id: uuid.UUID,
    payload: SessionFinish,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> SessionRead:
    """End the sync. With mark_watched (default) the title moves to the rankings, ready
    for everyone's scores."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    session = await sync_service.finish(db, party, session_id, payload.mark_watched)
    return await sync_service.session_read(db, session, me)


@router.post("/{session_id}/cancel", response_model=SessionRead, operation_id="cancel_sync")
async def cancel_sync(
    party_id: uuid.UUID,
    session_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> SessionRead:
    """Call the sync off (the title stays where it was)."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    session = await sync_service.cancel(db, party, session_id)
    return await sync_service.session_read(db, session, me)
