"""Parties, membership, permissions, and magic links.

Every party-scoped call goes through `membership()`, which turns the caller (a signed-in
user, or a guest holding a guest token) into their `PartyMember` row, and then one of
the `require_*` checks:

* leaders manage the party: settings, members, invite links, imports;
* members rank, add to and vote on the deck, roll the dice, and start a sync;
* guests (magic link, no account) can only see the rankings and take part in a sync.

Admins can manage any party as if they led it. An admin who isn't in the party gets a
stand-in leader row that is never saved (`is_admin_proxy`): it can change settings,
members, links and titles, but has no seat to rate, vote or sync from.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.core.errors import Conflict, Forbidden, Invalid, NotFound
from app.core.security import (
    GUEST_TOKEN_TYPE,
    create_guest_token,
    decode_access_token,
    encrypt_secret,
    generate_invite_token,
    hash_token,
)
from app.models.party import (
    Entry,
    EntryStatus,
    InviteLink,
    MemberRole,
    Party,
    PartyMember,
)
from app.models.user import User
from app.schemas.party import (
    InviteCreate,
    MemberAdd,
    MemberRead,
    MemberUpdate,
    PartyCreate,
    PartyRead,
    PartySummary,
    PartyUpdate,
)
from app.services import plex_service, server_settings, user_service

MAX_PARTIES_PER_USER = 50
MAX_MEMBERS = 200
MAX_ACTIVE_INVITES = 50


@dataclass
class Actor:
    """Who is calling: a user account, or a guest member of one party."""

    user: User | None = None
    guest: PartyMember | None = None


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime | None) -> datetime | None:
    # SQLite hands back naive datetimes; they are stored as UTC.
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


# ------------------------------------------------------------------------ actors


async def resolve_guest(db: AsyncSession, token: str) -> PartyMember | None:
    """The guest member behind a guest token, if it is valid and not expired."""
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != GUEST_TOKEN_TYPE:
        return None
    try:
        member_id = uuid.UUID(str(payload.get("sub")))
        party_id = uuid.UUID(str(payload.get("pid")))
    except ValueError:
        return None
    member = await db.get(PartyMember, member_id)
    if member is None or member.party_id != party_id or member.role != MemberRole.guest:
        return None
    expires = _aware(member.expires_at)
    if expires is not None and expires <= _now():
        return None
    return member


async def membership(
    db: AsyncSession, party_id: uuid.UUID, actor: Actor
) -> tuple[Party, PartyMember]:
    """The party and the caller's member row in it. 404 when they aren't in it, so a
    stranger can't tell whether a party exists."""
    party = await db.get(Party, party_id)
    if party is None:
        raise NotFound("Party not found")
    if actor.guest is not None:
        if actor.guest.party_id != party_id:
            raise NotFound("Party not found")
        return party, actor.guest
    if actor.user is None:
        raise NotFound("Party not found")
    result = await db.execute(
        select(PartyMember).where(
            PartyMember.party_id == party_id, PartyMember.user_id == actor.user.id
        )
    )
    member = result.scalar_one_or_none()
    if member is None:
        if not actor.user.is_admin:
            raise NotFound("Party not found")
        member = _admin_proxy(party, actor.user)
    if actor.user.is_admin:
        member._admin_access = True  # plain attribute, not a column: never saved
    return party, member


def _admin_proxy(party: Party, user: User) -> PartyMember:
    """A leader row for an admin who isn't in the party. Never added to the session."""
    member = PartyMember(
        id=uuid.uuid4(),
        party_id=party.id,
        user_id=user.id,
        display_name=(user.display_name or user.email.split("@")[0])[:80],
        role=MemberRole.leader,
    )
    member._admin_proxy = True
    return member


def is_admin_proxy(member: PartyMember) -> bool:
    """True for the stand-in row of an admin who isn't actually in the party."""
    return getattr(member, "_admin_proxy", False)


def has_admin_access(member: PartyMember) -> bool:
    return getattr(member, "_admin_access", False)


def is_leader(member: PartyMember) -> bool:
    """Leaders, and admins (who can manage every party)."""
    return member.role == MemberRole.leader or has_admin_access(member)


def author_id(member: PartyMember) -> uuid.UUID | None:
    """The member id to record as the author of something, None for an admin stand-in."""
    return None if is_admin_proxy(member) else member.id


def require_member(member: PartyMember) -> None:
    if member.role == MemberRole.guest:
        raise Forbidden("Guests can see the rankings and join a sync, but not do this")


def require_leader(member: PartyMember) -> None:
    if not is_leader(member):
        raise Forbidden("Only a party leader can do this")


def require_seat(member: PartyMember) -> None:
    """Things done as yourself in the party (scores, votes, syncs) need a real member row."""
    if is_admin_proxy(member):
        raise Forbidden("You're managing this party as an admin; join it to rate, vote or sync")


def require_user(actor: Actor) -> User:
    if actor.user is None:
        raise Forbidden("Sign in with an account to do this")
    return actor.user


# ------------------------------------------------------------------------ reading


def member_read(member: PartyMember, *, show_email: bool = False) -> MemberRead:
    user = member.user if member.user_id else None
    return MemberRead(
        id=member.id,
        display_name=member.display_name,
        role=member.role,
        has_account=member.user_id is not None,
        email=user.email if (show_email and user is not None) else None,
        expires_at=member.expires_at,
    )


async def _members(db: AsyncSession, party_id: uuid.UUID) -> list[PartyMember]:
    result = await db.execute(
        select(PartyMember)
        .options(selectinload(PartyMember.user))
        .where(PartyMember.party_id == party_id)
        .order_by(PartyMember.created_at)
    )
    members = list(result.scalars())
    now = _now()
    # Expired guests drop out of the member list (their ratings, if any, stay).
    return [
        m
        for m in members
        if not (m.role == MemberRole.guest and m.expires_at and _aware(m.expires_at) <= now)
    ]


async def party_read(db: AsyncSession, party: Party, me: PartyMember) -> PartyRead:
    leader = is_leader(me)
    members = await _members(db, party.id)
    me_row = next((m for m in members if m.id == me.id), me)
    if me_row is me and me.user_id and not is_admin_proxy(me):
        await db.refresh(me, ["user"])
    return PartyRead(
        id=party.id,
        name=party.name,
        services=list(party.services or []),
        allow_series_ratings=party.allow_series_ratings,
        countdown_seconds=party.countdown_seconds,
        plex_url=party.plex_url if leader else None,
        plex_configured=plex_service.configured(party),
        plex_shared=plex_service.uses_server_default(party),
        can_manage=leader,
        admin_view=is_admin_proxy(me),
        me=member_read(me_row, show_email=True),
        members=[member_read(m, show_email=leader) for m in members],
        created_at=party.created_at,
    )


async def list_parties(db: AsyncSession, actor: Actor) -> list[PartySummary]:
    if actor.guest is not None:
        rows = [(await db.get(Party, actor.guest.party_id), actor.guest)]
    else:
        user = require_user(actor)
        result = await db.execute(
            select(Party, PartyMember)
            .join(PartyMember, PartyMember.party_id == Party.id)
            .where(PartyMember.user_id == user.id)
            .order_by(Party.created_at)
        )
        rows = list(result.all())
    out: list[PartySummary] = []
    for party, member in rows:
        if party is None:
            continue
        counts = dict(
            (
                await db.execute(
                    select(Entry.status, func.count())
                    .where(Entry.party_id == party.id)
                    .group_by(Entry.status)
                )
            ).all()
        )
        n_members = await db.scalar(
            select(func.count()).select_from(PartyMember).where(PartyMember.party_id == party.id)
        )
        out.append(
            PartySummary(
                id=party.id,
                name=party.name,
                services=list(party.services or []),
                member_count=n_members or 0,
                deck_count=counts.get(EntryStatus.deck, 0),
                watched_count=counts.get(EntryStatus.watched, 0),
                my_role=member.role,
            )
        )
    return out


# ------------------------------------------------------------------------ writing


def _apply_plex(party: Party, url: str | None, token: str | None, *, url_set: bool) -> None:
    if url_set:
        party.plex_url = url
        if url is None:
            party.plex_token_enc = None
    if token is not None:
        party.plex_token_enc = encrypt_secret(token.strip()) if token.strip() else None


async def create_party(db: AsyncSession, user: User, payload: PartyCreate) -> Party:
    led = await db.scalar(select(func.count()).select_from(Party).where(Party.leader_id == user.id))
    if (led or 0) >= MAX_PARTIES_PER_USER:
        raise Invalid(f"You can lead at most {MAX_PARTIES_PER_USER} parties")
    party = Party(
        name=payload.name.strip(),
        leader_id=user.id,
        services=payload.services,
        allow_series_ratings=payload.allow_series_ratings,
        countdown_seconds=payload.countdown_seconds,
    )
    _apply_plex(party, payload.plex_url, payload.plex_token, url_set=True)
    db.add(party)
    await db.flush()
    db.add(
        PartyMember(
            party_id=party.id,
            user_id=user.id,
            display_name=(user.display_name or user.email.split("@")[0])[:80],
            role=MemberRole.leader,
        )
    )
    await db.commit()
    await db.refresh(party)
    return party


async def update_party(db: AsyncSession, party: Party, payload: PartyUpdate) -> Party:
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        party.name = data["name"].strip()
    if data.get("services") is not None:
        party.services = data["services"]
    if data.get("allow_series_ratings") is not None:
        party.allow_series_ratings = data["allow_series_ratings"]
    if data.get("countdown_seconds") is not None:
        party.countdown_seconds = data["countdown_seconds"]
    _apply_plex(party, data.get("plex_url"), data.get("plex_token"), url_set="plex_url" in data)
    await db.commit()
    await db.refresh(party)
    return party


async def delete_party(db: AsyncSession, party: Party) -> None:
    await db.delete(party)
    await db.commit()


async def _leader_count(db: AsyncSession, party_id: uuid.UUID) -> int:
    return (
        await db.scalar(
            select(func.count())
            .select_from(PartyMember)
            .where(PartyMember.party_id == party_id, PartyMember.role == MemberRole.leader)
        )
        or 0
    )


async def _member_count(db: AsyncSession, party_id: uuid.UUID) -> int:
    return (
        await db.scalar(
            select(func.count()).select_from(PartyMember).where(PartyMember.party_id == party_id)
        )
        or 0
    )


async def _user_member(
    db: AsyncSession, party_id: uuid.UUID, user_id: uuid.UUID
) -> PartyMember | None:
    result = await db.execute(
        select(PartyMember).where(PartyMember.party_id == party_id, PartyMember.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def add_member(db: AsyncSession, party: Party, payload: MemberAdd) -> PartyMember:
    if await _member_count(db, party.id) >= MAX_MEMBERS:
        raise Invalid(f"A party can have at most {MAX_MEMBERS} members")
    role = MemberRole(payload.role)
    if payload.email:
        user = await user_service.get_by_email(db, payload.email.strip())
        if user is None:
            raise NotFound(
                "No account with that email yet. Send them a member invite link instead"
            )
        if await _user_member(db, party.id, user.id):
            raise Conflict("They're already in this party")
        member = PartyMember(
            party_id=party.id,
            user_id=user.id,
            display_name=(payload.display_name or user.display_name or user.email)[:80],
            role=role,
        )
    elif payload.display_name:
        member = PartyMember(
            party_id=party.id, display_name=payload.display_name.strip(), role=MemberRole.member
        )
    else:
        raise Invalid("Give an email (an existing account) or a name (a placeholder)")
    db.add(member)
    await db.commit()
    await db.refresh(member, ["user"])
    return member


async def get_member(db: AsyncSession, party: Party, member_id: uuid.UUID) -> PartyMember:
    member = await db.get(PartyMember, member_id)
    if member is None or member.party_id != party.id:
        raise NotFound("Member not found")
    return member


async def update_member(
    db: AsyncSession, party: Party, member: PartyMember, payload: MemberUpdate
) -> PartyMember:
    if payload.display_name is not None:
        member.display_name = payload.display_name.strip()
    if payload.claim_email:
        if member.user_id is not None or member.role == MemberRole.guest:
            raise Invalid("Only a placeholder (no account yet) can be claimed")
        user = await user_service.get_by_email(db, payload.claim_email.strip())
        if user is None:
            raise NotFound("No account with that email")
        existing = await _user_member(db, party.id, user.id)
        if existing is not None:
            # The account already has a member row: move it over to the placeholder,
            # so the placeholder's ratings become theirs. Ratings they made as the old
            # row stay on it, so refuse when that would lose anything.
            from app.models.party import Rating

            n = await db.scalar(
                select(func.count()).select_from(Rating).where(Rating.member_id == existing.id)
            )
            if n:
                raise Conflict("That account already has ratings in this party")
            if existing.role == MemberRole.leader:
                member.role = MemberRole.leader
            await db.delete(existing)
            await db.flush()
        member.user_id = user.id
    if payload.role is not None:
        if member.role == MemberRole.guest or member.user_id is None:
            raise Invalid("Only members with an account can be leaders")
        new_role = MemberRole(payload.role)
        if member.role == MemberRole.leader and new_role != MemberRole.leader:
            if await _leader_count(db, party.id) <= 1:
                raise Invalid("A party needs at least one leader")
        member.role = new_role
    await db.commit()
    await db.refresh(member, ["user"])
    return member


async def remove_member(db: AsyncSession, party: Party, member: PartyMember) -> None:
    if member.role == MemberRole.leader and await _leader_count(db, party.id) <= 1:
        raise Invalid("A party needs at least one leader; make someone else leader first")
    await db.delete(member)
    await db.commit()


async def leave_party(db: AsyncSession, party: Party, member: PartyMember) -> None:
    await remove_member(db, party, member)


# ------------------------------------------------------------------------ invites


def invite_url(token: str) -> str:
    return f"{settings.public_url.rstrip('/')}/join/{token}"


async def list_invites(db: AsyncSession, party: Party) -> list[InviteLink]:
    result = await db.execute(
        select(InviteLink)
        .where(InviteLink.party_id == party.id)
        .order_by(InviteLink.created_at.desc())
    )
    return list(result.scalars())


async def create_invite(
    db: AsyncSession, party: Party, user: User | None, payload: InviteCreate
) -> tuple[InviteLink, str]:
    now = _now()
    active = [
        i
        for i in await list_invites(db, party)
        if not i.revoked and _aware(i.expires_at) > now
    ]
    if len(active) >= MAX_ACTIVE_INVITES:
        raise Invalid(f"At most {MAX_ACTIVE_INVITES} active links; revoke one first")
    hours = payload.expires_in_hours
    if payload.role == "guest":
        hours = min(hours, server_settings.current().max_guest_link_hours)
    token = generate_invite_token()
    invite = InviteLink(
        party_id=party.id,
        role=MemberRole(payload.role),
        label=payload.label.strip(),
        token_hash=hash_token(token),
        prefix=token[:10],
        expires_at=now + timedelta(hours=hours),
        max_uses=payload.max_uses,
        created_by_id=user.id if user else None,
    )
    db.add(invite)
    await db.commit()
    await db.refresh(invite)
    return invite, token


async def revoke_invite(db: AsyncSession, party: Party, invite_id: uuid.UUID) -> None:
    invite = await db.get(InviteLink, invite_id)
    if invite is None or invite.party_id != party.id:
        raise NotFound("Link not found")
    invite.revoked = True
    await db.commit()


def invite_problem(invite: InviteLink) -> str | None:
    if invite.revoked:
        return "This link was turned off by the party leader"
    if _aware(invite.expires_at) <= _now():
        return "This link has expired"
    if invite.max_uses is not None and invite.uses >= invite.max_uses:
        return "This link has been used up"
    return None


async def find_invite(db: AsyncSession, token: str) -> tuple[InviteLink, Party]:
    result = await db.execute(select(InviteLink).where(InviteLink.token_hash == hash_token(token)))
    invite = result.scalar_one_or_none()
    party = await db.get(Party, invite.party_id) if invite else None
    if invite is None or party is None:
        raise NotFound("This link doesn't exist")
    return invite, party


async def accept_invite(
    db: AsyncSession, token: str, actor: Actor, display_name: str | None
) -> tuple[Party, PartyMember, str | None]:
    """Join through a magic link. Guests get a guest token (third value); members join
    with their account (no token)."""
    # Lock the link so concurrent joins can't overrun max_uses.
    result = await db.execute(
        select(InviteLink).where(InviteLink.token_hash == hash_token(token)).with_for_update()
    )
    invite = result.scalar_one_or_none()
    party = await db.get(Party, invite.party_id) if invite else None
    if invite is None or party is None:
        raise NotFound("This link doesn't exist")
    problem = invite_problem(invite)
    if problem:
        raise Forbidden(problem)

    if invite.role == MemberRole.guest:
        name = (display_name or "").strip()
        if actor.user is not None and not name:
            name = actor.user.display_name
        if not name:
            raise Invalid("Pick a name so the party knows who's here")
        member = PartyMember(
            party_id=party.id,
            display_name=name[:80],
            role=MemberRole.guest,
            expires_at=invite.expires_at,
            invite_id=invite.id,
        )
        db.add(member)
        invite.uses += 1
        await db.commit()
        await db.refresh(member)
        guest_token = create_guest_token(member.id, party.id, _aware(invite.expires_at))
        return party, member, guest_token

    user = actor.user
    if user is None:
        raise Forbidden("Sign in or create an account first, then open the link again")
    existing = await _user_member(db, party.id, user.id)
    if existing is not None:
        return party, existing, None
    if await _member_count(db, party.id) >= MAX_MEMBERS:
        raise Invalid(f"A party can have at most {MAX_MEMBERS} members")
    member = PartyMember(
        party_id=party.id,
        user_id=user.id,
        display_name=((display_name or "").strip() or user.display_name or user.email)[:80],
        role=MemberRole.member,
        invite_id=invite.id,
    )
    db.add(member)
    invite.uses += 1
    await db.commit()
    await db.refresh(member)
    return party, member, None
