"""Entries (movies, TV seasons, whole series), rankings, the deck and its votes,
and Random Select."""
from __future__ import annotations

import random
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, Invalid, NotFound
from app.models.party import (
    DeckVote,
    Entry,
    EntryKind,
    EntryStatus,
    Party,
    PartyMember,
    Rating,
)
from app.schemas.party import (
    Candidate,
    EntryCreate,
    EntryRead,
    EntryUpdate,
    RandomRequest,
    RandomResult,
    RatingRead,
)
from app.services import party_service

MAX_ENTRIES_PER_PARTY = 5000

# Overridable in tests.
rng = random.SystemRandom()


def title_key(title: str) -> str:
    """Loose title match: case, punctuation and curly quotes don't matter."""
    t = title.casefold().replace("’", "'").replace("&", "and")
    return "".join(ch for ch in t if ch.isalnum())


def entry_read(entry: Entry, me: PartyMember | None) -> EntryRead:
    scores = [float(r.score) for r in entry.ratings]
    mine = next((r for r in entry.ratings if me is not None and r.member_id == me.id), None)
    return EntryRead(
        id=entry.id,
        kind=entry.kind,
        title=entry.title,
        year=entry.year,
        season=entry.season,
        status=entry.status,
        service=entry.service,
        tags=list(entry.tags or []),
        runtime_minutes=entry.runtime_minutes,
        release_date=entry.release_date,
        watched_on=entry.watched_on,
        notes=entry.notes or "",
        poster_url=entry.poster_url,
        tmdb_id=entry.tmdb_id,
        plex_key=entry.plex_key,
        added_by_id=entry.added_by_id,
        created_at=entry.created_at,
        ratings=[RatingRead(member_id=r.member_id, score=float(r.score)) for r in entry.ratings],
        average=round(sum(scores) / len(scores), 2) if scores else None,
        my_score=float(mine.score) if mine else None,
        votes=len(entry.votes),
        voted=any(me is not None and v.member_id == me.id for v in entry.votes),
    )


async def list_entries(
    db: AsyncSession,
    party: Party,
    *,
    status: EntryStatus | None = None,
    kind: EntryKind | None = None,
) -> list[Entry]:
    q = select(Entry).where(Entry.party_id == party.id)
    if status is not None:
        q = q.where(Entry.status == status)
    if kind is not None:
        q = q.where(Entry.kind == kind)
    result = await db.execute(q.order_by(Entry.created_at.desc()))
    return list(result.scalars())


async def get_entry(db: AsyncSession, party: Party, entry_id: uuid.UUID) -> Entry:
    entry = await db.get(Entry, entry_id)
    if entry is None or entry.party_id != party.id:
        raise NotFound("Title not found")
    return entry


def _check_season(party: Party, kind: EntryKind, season: int | None) -> int | None:
    if kind == EntryKind.movie:
        return None
    if season is None and not party.allow_series_ratings:
        raise Invalid(
            "This party ranks TV by season: pick a season (a leader can allow whole-series "
            "rankings in the party settings)"
        )
    return season


async def find_duplicate(
    db: AsyncSession, party: Party, kind: EntryKind, title: str, season: int | None
) -> Entry | None:
    key = title_key(title)
    result = await db.execute(
        select(Entry).where(Entry.party_id == party.id, Entry.kind == kind, Entry.season.is_(None)
                            if season is None else Entry.season == season)
    )
    return next((e for e in result.scalars() if title_key(e.title) == key), None)


async def create_entry(
    db: AsyncSession, party: Party, member: PartyMember, payload: EntryCreate
) -> Entry:
    count = await db.scalar(
        select(func.count()).select_from(Entry).where(Entry.party_id == party.id)
    )
    if (count or 0) >= MAX_ENTRIES_PER_PARTY:
        raise Invalid(f"A party can track at most {MAX_ENTRIES_PER_PARTY} titles")
    season = _check_season(party, payload.kind, payload.season)
    dup = await find_duplicate(db, party, payload.kind, payload.title, season)
    if dup is not None:
        where = {"deck": "on the deck", "watched": "in the rankings", "abandoned": "abandoned"}
        raise Conflict(f"{dup.title} is already {where[dup.status.value]}")
    data = payload.model_dump()
    data["season"] = season
    entry = Entry(party_id=party.id, added_by_id=party_service.author_id(member), **data)
    if entry.status == EntryStatus.watched and entry.watched_on is None:
        entry.watched_on = datetime.now(UTC).date()
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry


async def update_entry(
    db: AsyncSession, party: Party, entry: Entry, payload: EntryUpdate
) -> Entry:
    data = payload.model_dump(exclude_unset=True)
    if "season" in data:
        data["season"] = _check_season(party, entry.kind, data["season"])
    for field, value in data.items():
        if field in {"title", "status", "notes"} and value is None:
            continue
        if field == "tags" and value is None:
            continue
        setattr(entry, field, value)
    if data.get("status") == EntryStatus.watched and entry.watched_on is None:
        entry.watched_on = datetime.now(UTC).date()
    if entry.status != EntryStatus.deck:
        # Votes only mean something on the deck.
        entry.votes.clear()
    await db.commit()
    await db.refresh(entry)
    return entry


async def delete_entry(db: AsyncSession, entry: Entry) -> None:
    await db.delete(entry)
    await db.commit()


# ------------------------------------------------------------------------ ratings


async def set_rating(
    db: AsyncSession, entry: Entry, member: PartyMember, score: Decimal
) -> Entry:
    if entry.status == EntryStatus.deck:
        raise Invalid("Watch it first: rank a title once it's off the deck")
    score = Decimal(score).quantize(Decimal("0.1"))
    existing = next((r for r in entry.ratings if r.member_id == member.id), None)
    if existing is not None:
        existing.score = score
    else:
        entry.ratings.append(Rating(entry_id=entry.id, member_id=member.id, score=score))
    await db.commit()
    await db.refresh(entry)
    return entry


async def clear_rating(db: AsyncSession, entry: Entry, member: PartyMember) -> Entry:
    existing = next((r for r in entry.ratings if r.member_id == member.id), None)
    if existing is not None:
        entry.ratings.remove(existing)
        await db.commit()
        await db.refresh(entry)
    return entry


# -------------------------------------------------------------------------- votes


async def set_vote(db: AsyncSession, entry: Entry, member: PartyMember, voted: bool) -> Entry:
    if entry.status != EntryStatus.deck:
        raise Invalid("Only titles on the deck can be upvoted")
    existing = next((v for v in entry.votes if v.member_id == member.id), None)
    if voted and existing is None:
        entry.votes.append(DeckVote(entry_id=entry.id, member_id=member.id))
    elif not voted and existing is not None:
        entry.votes.remove(existing)
    await db.commit()
    await db.refresh(entry)
    return entry


# ------------------------------------------------------------------ random select


def _kind_ok(kind: EntryKind, wanted: str) -> bool:
    return wanted == "any" or kind.value == wanted


async def random_pick(
    db: AsyncSession, party: Party, member: PartyMember, req: RandomRequest
) -> RandomResult:
    if req.mode == "deck":
        deck = [
            e
            for e in await list_entries(db, party, status=EntryStatus.deck)
            if _kind_ok(e.kind, req.kind)
        ]
        if not deck:
            raise NotFound("The deck is empty. Add something, or roll for something new")
        weights = [1 + (len(e.votes) if req.weighted else 0) for e in deck]
        pick = rng.choices(deck, weights=weights, k=1)[0]
        return RandomResult(mode="deck", entry=entry_read(pick, member), pool_size=len(deck))

    from app.services import plex_service, tmdb_service

    known = {(e.kind, title_key(e.title)) for e in await list_entries(db, party)}
    pool: list[Candidate] = []
    if plex_service.configured(party):
        pool.extend(await plex_service.library(party))
    if not pool and tmdb_service.configured():
        pool.extend(await tmdb_service.discover(party, req.kind))
    pool = [
        c for c in pool if _kind_ok(c.kind, req.kind) and (c.kind, title_key(c.title)) not in known
    ]
    if not pool:
        if not plex_service.configured(party) and not tmdb_service.configured():
            raise Invalid(
                "Something new needs a catalog: connect Plex in the party settings, or set "
                "TMDB_API_KEY on the server"
            )
        raise NotFound("Couldn't find anything you haven't already watched or queued")
    pick = rng.choice(pool)
    if pick.source == "plex" and tmdb_service.configured() and not pick.poster_url:
        await tmdb_service.decorate(pick)
    return RandomResult(mode="discover", candidate=pick, pool_size=len(pool))


async def entry_from_candidate(
    db: AsyncSession, party: Party, member: PartyMember, c: Candidate
) -> Entry:
    """Put an outside pick on the deck (or reuse the matching entry)."""
    season = 1 if c.kind == EntryKind.tv and not party.allow_series_ratings else None
    dup = await find_duplicate(db, party, c.kind, c.title, season)
    if dup is not None:
        return dup
    return await create_entry(
        db,
        party,
        member,
        EntryCreate(
            kind=c.kind,
            title=c.title,
            year=c.year,
            season=season,
            service=c.service,
            poster_url=c.poster_url,
            tmdb_id=c.tmdb_id,
            plex_key=c.plex_key,
            runtime_minutes=c.runtime_minutes,
            notes=c.overview[:5000],
        ),
    )
