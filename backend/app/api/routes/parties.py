"""Parties: create and configure, members, magic links, Notion import, Plex."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_actor, get_optional_actor
from app.config import settings
from app.core.errors import Invalid
from app.db import get_db
from app.schemas.party import (
    GuestSession,
    ImportSummary,
    InviteAccept,
    InviteCreate,
    InviteCreated,
    InvitePreview,
    InviteRead,
    JoinResult,
    MemberAdd,
    MemberRead,
    MemberUpdate,
    NotionApiImport,
    PartyCreate,
    PartyRead,
    PartySummary,
    PartyUpdate,
    PlexStatus,
)
from app.services import notion_import, party_service, plex_service
from app.services.party_service import Actor

router = APIRouter(prefix="/parties", tags=["parties"])
invites_router = APIRouter(prefix="/invites", tags=["invites"])


@router.get("", response_model=list[PartySummary], operation_id="list_parties")
async def list_parties(
    actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
) -> list[PartySummary]:
    """The parties you're in, with your role and how much each one is tracking."""
    return await party_service.list_parties(db, actor)


@router.post(
    "",
    response_model=PartyRead,
    status_code=status.HTTP_201_CREATED,
    operation_id="create_party",
)
async def create_party(
    payload: PartyCreate, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
) -> PartyRead:
    """Start a party: you become its leader. Name it and pick the streaming services
    (see list_services) the group can watch on; plex_url + plex_token connect a Plex server."""
    user = party_service.require_user(actor)
    party = await party_service.create_party(db, user, payload)
    _, me = await party_service.membership(db, party.id, actor)
    return await party_service.party_read(db, party, me)


@router.get("/{party_id}", response_model=PartyRead, operation_id="get_party")
async def get_party(
    party_id: uuid.UUID, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
) -> PartyRead:
    """A party's settings and members, and who you are in it."""
    party, me = await party_service.membership(db, party_id, actor)
    return await party_service.party_read(db, party, me)


@router.patch("/{party_id}", response_model=PartyRead, operation_id="update_party")
async def update_party(
    party_id: uuid.UUID,
    payload: PartyUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> PartyRead:
    """Change a party's name, services, TV ranking rule, countdown or Plex connection
    (leaders). Only the fields you send change."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_leader(me)
    party = await party_service.update_party(db, party, payload)
    return await party_service.party_read(db, party, me)


@router.delete(
    "/{party_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="delete_party"
)
async def delete_party(
    party_id: uuid.UUID, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
) -> Response:
    """Delete a party and everything in it: rankings, deck, links (leaders). Can't be undone."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_leader(me)
    await party_service.delete_party(db, party)
    return Response(status_code=204)


# ------------------------------------------------------------------------ members


@router.post(
    "/{party_id}/members",
    response_model=MemberRead,
    status_code=status.HTTP_201_CREATED,
    operation_id="add_member",
)
async def add_member(
    party_id: uuid.UUID,
    payload: MemberAdd,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> MemberRead:
    """Add someone (leaders): an existing account by email, or a placeholder by name that
    can be ranked for now and claimed by a real account later."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_leader(me)
    member = await party_service.add_member(db, party, payload)
    return party_service.member_read(member, show_email=True)


@router.patch(
    "/{party_id}/members/{member_id}", response_model=MemberRead, operation_id="update_member"
)
async def update_member(
    party_id: uuid.UUID,
    member_id: uuid.UUID,
    payload: MemberUpdate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> MemberRead:
    """Rename a member, make them a leader (or not), or attach a placeholder to an account
    by email so its ratings become theirs (leaders; anyone may rename themselves)."""
    party, me = await party_service.membership(db, party_id, actor)
    member = await party_service.get_member(db, party, member_id)
    if member.id != me.id or payload.role is not None or payload.claim_email is not None:
        party_service.require_leader(me)
    member = await party_service.update_member(db, party, member, payload)
    return party_service.member_read(member, show_email=party_service.is_leader(me))


@router.delete(
    "/{party_id}/members/{member_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="remove_member",
)
async def remove_member(
    party_id: uuid.UUID,
    member_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Remove someone from the party, ratings and all (leaders; anyone can remove themselves
    to leave)."""
    party, me = await party_service.membership(db, party_id, actor)
    member = await party_service.get_member(db, party, member_id)
    if member.id != me.id:
        party_service.require_leader(me)
    await party_service.remove_member(db, party, member)
    return Response(status_code=204)


# ------------------------------------------------------------------------ invites


@router.get("/{party_id}/invites", response_model=list[InviteRead], operation_id="list_invites")
async def list_invites(
    party_id: uuid.UUID, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
) -> list[InviteRead]:
    """The party's magic links (leaders). Links themselves are only shown when created."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_leader(me)
    return await party_service.list_invites(db, party)


@router.post(
    "/{party_id}/invites",
    response_model=InviteCreated,
    status_code=status.HTTP_201_CREATED,
    operation_id="create_invite",
)
async def create_invite(
    party_id: uuid.UUID,
    payload: InviteCreate,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> InviteCreated:
    """Make a magic link (leaders). role "guest": temporary access without an account, to
    see the rankings and join a sync. role "member": people sign in or sign up, then join."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_leader(me)
    invite, token = await party_service.create_invite(db, party, actor.user, payload)
    return InviteCreated(
        **InviteRead.model_validate(invite).model_dump(),
        token=token,
        url=party_service.invite_url(token),
    )


@router.delete(
    "/{party_id}/invites/{invite_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="revoke_invite",
)
async def revoke_invite(
    party_id: uuid.UUID,
    invite_id: uuid.UUID,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Turn a magic link off (leaders). Guests who already joined keep access until it
    would have expired; remove them as members to cut them off now."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_leader(me)
    await party_service.revoke_invite(db, party, invite_id)
    return Response(status_code=204)


@invites_router.get("/{token}", response_model=InvitePreview, operation_id="preview_invite")
async def preview_invite(token: str, db: AsyncSession = Depends(get_db)) -> InvitePreview:
    """What a magic link leads to (public): the party's name, the role, and whether it
    still works."""
    invite, party = await party_service.find_invite(db, token)
    problem = party_service.invite_problem(invite)
    return InvitePreview(
        party_name=party.name,
        role=invite.role,
        valid=problem is None,
        reason=problem,
        expires_at=invite.expires_at,
    )


@invites_router.post(
    "/{token}/accept", response_model=GuestSession | JoinResult, operation_id="accept_invite"
)
async def accept_invite(
    token: str,
    payload: InviteAccept,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> GuestSession | JoinResult:
    """Join through a magic link. Guest links return a guest token (send it as the bearer
    for that party). Member links need you signed in and add your account."""
    party, member, guest_token = await party_service.accept_invite(
        db, token, actor, payload.display_name
    )
    if guest_token is not None:
        return GuestSession(
            access_token=guest_token,
            party_id=party.id,
            member=party_service.member_read(member),
            expires_at=member.expires_at,
        )
    await db.refresh(member, ["user"])
    return JoinResult(party_id=party.id, member=party_service.member_read(member, show_email=True))


# ------------------------------------------------------------------------- import


_RATER_MAP = TypeAdapter(dict[str, uuid.UUID])


@router.post(
    "/{party_id}/import/notion",
    response_model=ImportSummary,
    operation_id="import_notion_file",
)
async def import_notion_file(
    party_id: uuid.UUID,
    file: UploadFile = File(description="A Notion CSV export, or JSON rows"),
    dry_run: bool = Form(default=False),
    raters: str = Form(
        default="{}",
        description='JSON object: rating column -> member id, e.g. {"Joe’s Rating": "…"}',
    ),
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> ImportSummary:
    """Import a Notion movie tracker from a file (leaders). Try dry_run first: it reports
    the rating columns it found and who they map to, without saving anything."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_leader(me)
    try:
        mapping = _RATER_MAP.validate_json(raters or "{}")
    except ValidationError:
        raise Invalid("raters must be a JSON object of column -> member id") from None
    data = await file.read(settings.max_import_bytes + 1)
    rows = notion_import.parse_file(data, file.filename or "")
    return await notion_import.run_import(db, party, me, rows, raters=mapping, dry_run=dry_run)


@router.post(
    "/{party_id}/import/notion-api",
    response_model=ImportSummary,
    operation_id="import_notion_database",
)
async def import_notion_database(
    party_id: uuid.UUID,
    payload: NotionApiImport,
    actor: Actor = Depends(get_actor),
    db: AsyncSession = Depends(get_db),
) -> ImportSummary:
    """Import straight from a Notion database by id or link (leaders). Needs NOTION_TOKEN
    on the server, with the database shared to that integration."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_leader(me)
    rows = await notion_import.fetch_notion(payload.database_id)
    return await notion_import.run_import(
        db, party, me, rows, raters=payload.raters, dry_run=payload.dry_run
    )


# --------------------------------------------------------------------------- plex


@router.post("/{party_id}/plex/test", response_model=PlexStatus, operation_id="test_plex")
async def test_plex(
    party_id: uuid.UUID, actor: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
) -> PlexStatus:
    """Check the party's Plex connection and list its movie and TV libraries (leaders)."""
    party, me = await party_service.membership(db, party_id, actor)
    party_service.require_leader(me)
    if not plex_service.configured(party):
        return PlexStatus(ok=False, error="Add the Plex server URL and token first")
    return await plex_service.status(party)
