"""Admin dashboard: every account, every party, and server-wide numbers.

Admins are ordinary users with `is_admin`; party_service lets them manage any party.
Admins can't demote, deactivate or delete themselves here, so there is always at least
one admin who can sign in.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import Conflict, Forbidden, Invalid, NotFound
from app.core.security import hash_password
from app.models.api_key import ApiKey
from app.models.party import (
    DeckVote,
    Entry,
    EntryStatus,
    InviteLink,
    MemberRole,
    Party,
    PartyMember,
    Rating,
    WatchSession,
)
from app.models.user import User
from app.schemas.admin import (
    AdminPartyRead,
    AdminStats,
    AdminUserCreate,
    AdminUserPage,
    AdminUserRead,
    AdminUserUpdate,
    CountByDay,
    TopParty,
)
from app.schemas.user import UserRead
from app.services import plex_service, user_service


def _count_of(model: type) -> Select:
    return select(func.count()).select_from(model)


def _now() -> datetime:
    return datetime.now(UTC)


async def _count(db: AsyncSession, stmt) -> int:
    return int(await db.scalar(stmt) or 0)


# ------------------------------------------------------------------------- users


async def _user_party_counts(db: AsyncSession, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not user_ids:
        return {}
    rows = await db.execute(
        select(PartyMember.user_id, func.count())
        .where(PartyMember.user_id.in_(user_ids))
        .group_by(PartyMember.user_id)
    )
    return dict(rows.all())


def _user_read(user: User, party_count: int = 0) -> AdminUserRead:
    return AdminUserRead(
        **UserRead.model_validate(user).model_dump(),
        party_count=party_count,
        admin_from_env=user.email in settings.admin_email_set,
    )


async def list_users(
    db: AsyncSession, *, q: str = "", offset: int = 0, limit: int = 50
) -> AdminUserPage:
    stmt = select(User)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(func.lower(User.email).like(like), func.lower(User.display_name).like(like))
        )
    total = await _count(db, select(func.count()).select_from(stmt.subquery()))
    page = stmt.order_by(User.created_at.desc()).offset(offset).limit(limit)
    users = list((await db.execute(page)).scalars())
    counts = await _user_party_counts(db, [u.id for u in users])
    return AdminUserPage(items=[_user_read(u, counts.get(u.id, 0)) for u in users], total=total)


async def get_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    return user


async def user_read(db: AsyncSession, user: User) -> AdminUserRead:
    return _user_read(user, (await _user_party_counts(db, [user.id])).get(user.id, 0))


async def create_user(db: AsyncSession, payload: AdminUserCreate) -> AdminUserRead:
    user = await user_service.create_user(
        db, email=payload.email, password=payload.password, display_name=payload.display_name
    )
    if payload.is_admin and not user.is_admin:
        user.is_admin = True
        await db.commit()
        await db.refresh(user)
    return await user_read(db, user)


async def update_user(
    db: AsyncSession, me: User, user: User, payload: AdminUserUpdate
) -> AdminUserRead:
    data = payload.model_dump(exclude_unset=True)
    if user.id == me.id and (data.get("is_admin") is False or data.get("is_active") is False):
        raise Forbidden("You can't remove your own admin role or turn off your own account")
    if data.get("is_admin") is False and user.email in settings.admin_email_set:
        raise Invalid(
            "They're an admin by the server's environment (ADMIN_EMAILS or "
            "COTERIE_ADMIN_EMAIL), so it would come straight back; remove them there"
        )
    if data.get("email") and data["email"].lower() != user.email:
        if await user_service.get_by_email(db, data["email"]):
            raise Conflict("Another account already uses that email")
        user.email = data["email"].lower()
    if data.get("display_name") is not None:
        user.display_name = data["display_name"].strip() or user.email.split("@")[0]
    if data.get("password"):
        user.hashed_password = await asyncio.to_thread(hash_password, data["password"])
    if data.get("is_active") is not None:
        user.is_active = data["is_active"]
    if data.get("is_admin") is not None:
        user.is_admin = data["is_admin"]
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise Conflict("Another account already uses that email") from None
    await db.refresh(user)
    return await user_read(db, user)


async def delete_user(db: AsyncSession, me: User, user: User) -> None:
    """Delete an account. Their party memberships stay as placeholders (keeping their
    scores, under the same name); where they were the only leader, the party's longest-
    standing member with an account takes over. Refused while they lead a party nobody
    else with an account is in: delete that party, or add someone to lead it, first."""
    if user.id == me.id:
        raise Forbidden("You can't delete your own account here")
    led = list(
        (
            await db.execute(
                select(PartyMember.party_id)
                .join(Party, Party.id == PartyMember.party_id)
                .where(PartyMember.user_id == user.id, PartyMember.role == MemberRole.leader)
            )
        ).scalars()
    )
    if led:
        others = (
            select(PartyMember.party_id)
            .where(
                PartyMember.party_id.in_(led),
                PartyMember.user_id.is_not(None),
                PartyMember.user_id != user.id,
                PartyMember.role != MemberRole.guest,
            )
            .distinct()
        )
        orphaned = set(led) - set((await db.execute(others)).scalars())
        if orphaned:
            stmt = select(Party.name).where(Party.id.in_(orphaned)).order_by(Party.name)
            names = (await db.execute(stmt)).scalars()
            raise Conflict(
                f"{user.email} is the only person with an account in "
                f"{', '.join(names)}. Delete that party or add someone to lead it first"
            )
    # Explicit rather than relying on ON DELETE, so SQLite (tests) behaves like Postgres.
    await db.execute(
        update(PartyMember)
        .where(PartyMember.user_id == user.id)
        .values(user_id=None, role=MemberRole.member)
    )
    await db.execute(update(Party).where(Party.leader_id == user.id).values(leader_id=None))
    await db.execute(
        update(InviteLink).where(InviteLink.created_by_id == user.id).values(created_by_id=None)
    )
    await db.execute(delete(ApiKey).where(ApiKey.user_id == user.id))
    await db.execute(delete(User).where(User.id == user.id))
    for party_id in led:
        # Another leader with an account takes over; else the oldest member with one.
        heir = (
            await db.execute(
                select(PartyMember)
                .where(
                    PartyMember.party_id == party_id,
                    PartyMember.user_id.is_not(None),
                    PartyMember.role != MemberRole.guest,
                )
                .order_by((PartyMember.role == MemberRole.leader).desc(), PartyMember.created_at)
                .limit(1)
            )
        ).scalar_one()  # exists: checked above
        heir.role = MemberRole.leader
        await db.execute(update(Party).where(Party.id == party_id).values(leader_id=heir.user_id))
    await db.commit()


# --------------------------------------------------------------------- parties


async def list_parties(
    db: AsyncSession, *, q: str = "", offset: int = 0, limit: int = 100
) -> list[AdminPartyRead]:
    stmt = select(Party)
    if q.strip():
        stmt = stmt.where(func.lower(Party.name).like(f"%{q.strip().lower()}%"))
    page = stmt.order_by(Party.created_at.desc()).offset(offset).limit(limit)
    parties = list((await db.execute(page)).scalars())
    ids = [p.id for p in parties]
    if not ids:
        return []
    members = dict(
        (
            await db.execute(
                select(PartyMember.party_id, func.count())
                .where(PartyMember.party_id.in_(ids))
                .group_by(PartyMember.party_id)
            )
        ).all()
    )
    entries: dict[tuple[uuid.UUID, EntryStatus], int] = {
        (pid, status): n
        for pid, status, n in (
            await db.execute(
                select(Entry.party_id, Entry.status, func.count())
                .where(Entry.party_id.in_(ids))
                .group_by(Entry.party_id, Entry.status)
            )
        ).all()
    }
    leaders: dict[uuid.UUID, tuple[str, str | None]] = {}
    for pid, name, email in (
        await db.execute(
            select(PartyMember.party_id, PartyMember.display_name, User.email)
            .outerjoin(User, User.id == PartyMember.user_id)
            .where(PartyMember.party_id.in_(ids), PartyMember.role == MemberRole.leader)
            .order_by(PartyMember.created_at)
        )
    ).all():
        leaders.setdefault(pid, (name, email))
    return [
        AdminPartyRead(
            id=p.id,
            name=p.name,
            leader_name=leaders.get(p.id, (None, None))[0],
            leader_email=leaders.get(p.id, (None, None))[1],
            member_count=members.get(p.id, 0),
            deck_count=entries.get((p.id, EntryStatus.deck), 0),
            watched_count=entries.get((p.id, EntryStatus.watched), 0),
            plex_configured=plex_service.configured(p),
            created_at=p.created_at,
        )
        for p in parties
    ]


# ------------------------------------------------------------------- statistics


async def stats(db: AsyncSession) -> AdminStats:
    now = _now()
    month_ago = now - timedelta(days=30)

    entry_counts = dict(
        (await db.execute(select(Entry.status, func.count()).group_by(Entry.status))).all()
    )
    roles = dict(
        (
            await db.execute(
                select(PartyMember.role, func.count())
                .where(
                    or_(
                        PartyMember.role != MemberRole.guest,
                        PartyMember.expires_at.is_(None),
                        PartyMember.expires_at > now,
                    )
                )
                .group_by(PartyMember.role)
            )
        ).all()
    )
    # Bucketed here rather than in SQL: date functions differ between Postgres and SQLite.
    per_day: dict[str, int] = {}
    for (created,) in (
        await db.execute(select(User.created_at).where(User.created_at >= month_ago))
    ).all():
        key = created.date().isoformat()
        per_day[key] = per_day.get(key, 0) + 1
    watched = (
        select(Entry.party_id, func.count().label("n"))
        .where(Entry.status == EntryStatus.watched)
        .group_by(Entry.party_id)
        .subquery()
    )
    member_n = (
        select(PartyMember.party_id, func.count().label("m"))
        .group_by(PartyMember.party_id)
        .subquery()
    )
    top = (
        await db.execute(
            select(Party.id, Party.name, watched.c.n, func.coalesce(member_n.c.m, 0))
            .join(watched, watched.c.party_id == Party.id)
            .outerjoin(member_n, member_n.c.party_id == Party.id)
            .order_by(watched.c.n.desc(), Party.name)
            .limit(5)
        )
    ).all()
    return AdminStats(
        users=await _count(db, _count_of(User)),
        active_users=await _count(db, _count_of(User).where(User.is_active.is_(True))),
        admins=await _count(db, _count_of(User).where(User.is_admin.is_(True))),
        new_users_30d=await _count(db, _count_of(User).where(User.created_at >= month_ago)),
        parties=await _count(db, _count_of(Party)),
        members=await _count(
            db,
            _count_of(PartyMember).where(
                PartyMember.user_id.is_not(None), PartyMember.role != MemberRole.guest
            ),
        ),
        placeholders=await _count(
            db,
            _count_of(PartyMember).where(
                PartyMember.user_id.is_(None), PartyMember.role != MemberRole.guest
            ),
        ),
        active_guests=roles.get(MemberRole.guest, 0),
        entries=sum(entry_counts.values()),
        deck=entry_counts.get(EntryStatus.deck, 0),
        watched=entry_counts.get(EntryStatus.watched, 0),
        abandoned=entry_counts.get(EntryStatus.abandoned, 0),
        ratings=await _count(db, _count_of(Rating)),
        votes=await _count(db, _count_of(DeckVote)),
        syncs=await _count(db, _count_of(WatchSession)),
        syncs_30d=await _count(
            db, _count_of(WatchSession).where(WatchSession.created_at >= month_ago)
        ),
        active_invites=await _count(
            db,
            _count_of(InviteLink).where(
                InviteLink.revoked.is_(False),
                InviteLink.expires_at > now,
                or_(InviteLink.max_uses.is_(None), InviteLink.uses < InviteLink.max_uses),
            ),
        ),
        api_keys=await _count(db, _count_of(ApiKey)),
        roles={MemberRole(k): v for k, v in roles.items()},
        signups_by_day=[CountByDay(day=d, count=n) for d, n in sorted(per_day.items())],
        top_parties=[
            TopParty(id=pid, name=name, watched_count=n, member_count=m)
            for pid, name, n, m in top
        ],
    )
