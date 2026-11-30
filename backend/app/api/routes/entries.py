"""Entries: rankings, the deck, votes, search, Random Select."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_actor
from app.core.errors import Forbidden, Upstream
from app.db import get_db
from app.models.party import EntryKind, EntryStatus
from app.schemas.party import (
    Candidate,
    EntryCreate,
    EntryRead,
    EntryUpdate,
    RandomRequest,
    RandomResult,
    RatingSet,
    SearchResults,
    VoteResult,
)
from app.services import entry_service, party_service, plex_service, tmdb_service
from app.services.party_service import Actor

router = APIRouter(prefix="/parties/{party_id}", tags=["entries"])


@router.get("/entries", response_model=list[EntryRead], operation_id="list_entries")
async def list_entries(
    party_id: uuid.UUID,
    status_: EntryStatus | None = Query(default=None, alias="status"),
    kind: EntryKind | None = None,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> list[EntryRead]:
    """Everything the party tracks, with every member's score and the average. Filter by
    status (deck, watched, abandoned) and kind (movie, tv). Guests see watched titles."""
    party, me = await party_service.membership(db, party_id, actor)
    if me.role.value == "guest":
        status_ = EntryStatus.watched
    entries = await entry_service.list_entries(db, party, status=status_, kind=kind)
    return [entry_service.entry_read(e, me) for e in entries]


@router.post(
    "/entries",
    response_model=EntryRead,
    status_code=status.HTTP_201_CREATED,
    operation_id="add_entry",
)
async def add_entry(
    party_id: uuid.UUID,
    payload: EntryCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> EntryRead:
    """Add a movie or TV season, on the deck (default) or straight into the rankings
    (status "watched"). TV needs a season unless the party allows whole-series rankings."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    entry = await entry_service.create_entry(db, party, me, payload)
    return entry_service.entry_read(entry, me)


@router.get("/entries/{entry_id}", response_model=EntryRead, operation_id="get_entry")
async def get_entry(
    party_id: uuid.UUID,
    entry_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> EntryRead:
    """One title with its scores and votes."""
    party, me = await party_service.membership(db, party_id, actor)
    entry = await entry_service.get_entry(db, party, entry_id)
    if me.role.value == "guest" and entry.status != EntryStatus.watched:
        party_service.require_member(me)
    return entry_service.entry_read(entry, me)


@router.patch("/entries/{entry_id}", response_model=EntryRead, operation_id="update_entry")
async def update_entry(
    party_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: EntryUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> EntryRead:
    """Edit a title, or move it: status deck -> watched logs a watch; abandoned means you
    gave up on it. Only the fields you send change."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    entry = await entry_service.get_entry(db, party, entry_id)
    entry = await entry_service.update_entry(db, party, entry, payload)
    return entry_service.entry_read(entry, me)


@router.delete(
    "/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="delete_entry"
)
async def delete_entry(
    party_id: uuid.UUID,
    entry_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Delete a title and its scores (leaders, or whoever added it)."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    entry = await entry_service.get_entry(db, party, entry_id)
    if entry.added_by_id != me.id:
        party_service.require_leader(me)
    await entry_service.delete_entry(db, entry)
    return Response(status_code=204)


@router.put(
    "/entries/{entry_id}/ratings/me", response_model=EntryRead, operation_id="rate_entry"
)
async def rate_entry(
    party_id: uuid.UUID,
    entry_id: uuid.UUID,
    payload: RatingSet,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> EntryRead:
    """Give a watched title your score: 0 (didn't watch / fell asleep) to 10 (greatest of
    all time), one decimal place."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    party_service.require_seat(me)
    entry = await entry_service.get_entry(db, party, entry_id)
    entry = await entry_service.set_rating(db, entry, me, payload.score)
    return entry_service.entry_read(entry, me)


@router.delete(
    "/entries/{entry_id}/ratings/me", response_model=EntryRead, operation_id="unrate_entry"
)
async def unrate_entry(
    party_id: uuid.UUID,
    entry_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> EntryRead:
    """Take your score off a title."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    party_service.require_seat(me)
    entry = await entry_service.get_entry(db, party, entry_id)
    entry = await entry_service.clear_rating(db, entry, me)
    return entry_service.entry_read(entry, me)


@router.put(
    "/entries/{entry_id}/ratings/{member_id}",
    response_model=EntryRead,
    operation_id="rate_entry_for_member",
)
async def rate_entry_for_member(
    party_id: uuid.UUID,
    entry_id: uuid.UUID,
    member_id: uuid.UUID,
    payload: RatingSet,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> EntryRead:
    """Score a title on behalf of a placeholder member, who has no account to do it
    themselves (leaders)."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_leader(me)
    member = await party_service.get_member(db, party, member_id)
    if member.user_id is not None or member.role.value == "guest":
        raise Forbidden("Only placeholders can be scored for; people with accounts rate themselves")
    entry = await entry_service.get_entry(db, party, entry_id)
    entry = await entry_service.set_rating(db, entry, member, payload.score)
    return entry_service.entry_read(entry, me)


@router.put("/entries/{entry_id}/vote", response_model=VoteResult, operation_id="upvote_entry")
async def upvote_entry(
    party_id: uuid.UUID,
    entry_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> VoteResult:
    """Upvote a title on the deck (once per member)."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    party_service.require_seat(me)
    entry = await entry_service.get_entry(db, party, entry_id)
    entry = await entry_service.set_vote(db, entry, me, True)
    return VoteResult(votes=len(entry.votes), voted=True)


@router.delete(
    "/entries/{entry_id}/vote", response_model=VoteResult, operation_id="remove_upvote"
)
async def remove_upvote(
    party_id: uuid.UUID,
    entry_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> VoteResult:
    """Take back your upvote."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    party_service.require_seat(me)
    entry = await entry_service.get_entry(db, party, entry_id)
    entry = await entry_service.set_vote(db, entry, me, False)
    return VoteResult(votes=len(entry.votes), voted=False)


@router.post("/random", response_model=RandomResult, operation_id="random_pick")
async def random_pick(
    party_id: uuid.UUID,
    payload: RandomRequest,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> RandomResult:
    """Pick what to watch next. mode "deck" draws from the deck (each upvote adds a ticket
    when weighted); mode "discover" picks something that's neither on the deck nor watched,
    from the party's Plex server or TMDB (limited to the party's services)."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    return await entry_service.random_pick(db, party, me, payload)


@router.post(
    "/entries/from-candidate",
    response_model=EntryRead,
    status_code=status.HTTP_201_CREATED,
    operation_id="add_candidate_to_deck",
)
async def add_candidate_to_deck(
    party_id: uuid.UUID,
    payload: Candidate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> EntryRead:
    """Put a search result or a "discover" pick on the deck (returns the existing entry if
    the party already has it)."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    entry = await entry_service.entry_from_candidate(db, party, me, payload)
    return entry_service.entry_read(entry, me)


@router.get("/search", response_model=SearchResults, operation_id="search_titles")
async def search_titles(
    party_id: uuid.UUID,
    q: str = Query(min_length=1, max_length=200),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> SearchResults:
    """Search for titles to add: the party's Plex libraries and/or TMDB, whichever are set up."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_member(me)
    results: list[Candidate] = []
    sources: list[str] = []
    if plex_service.configured(party):
        try:
            results.extend(await plex_service.search(party, q))
            sources.append("plex")
        except Upstream:
            pass
    if tmdb_service.configured():
        try:
            results.extend(await tmdb_service.search(q))
            sources.append("tmdb")
        except Upstream:
            pass
    return SearchResults(results=results, sources=sources)


@router.post("/entries/posters", response_model=dict, operation_id="fill_posters")
async def fill_posters(
    party_id: uuid.UUID, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
) -> dict:
    """Look up posters on TMDB for up to 100 titles that have none (leaders). Call again
    to continue."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_leader(me)
    if not tmdb_service.configured():
        return {"filled": 0, "remaining": None, "error": "TMDB_API_KEY isn't set on the server"}
    entries = await entry_service.list_entries(db, party)
    filled = await tmdb_service.enrich(entries)
    await db.commit()
    remaining = sum(1 for e in entries if not e.poster_url)
    return {"filled": filled, "remaining": remaining}
