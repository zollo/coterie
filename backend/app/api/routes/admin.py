"""Admin dashboard API (admins only): accounts, parties, server settings, statistics.

Admins also manage any party through the regular party routes (party_service grants
them leader rights), so there are no admin copies of those here.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_admin_user
from app.core.errors import Upstream
from app.db import get_db
from app.models.user import User
from app.schemas.admin import (
    AdminPartyRead,
    AdminStats,
    AdminUserCreate,
    AdminUserPage,
    AdminUserRead,
    AdminUserUpdate,
    IntegrationCheck,
    ServerSettingsRead,
    ServerSettingsUpdate,
)
from app.schemas.party import PlexStatus
from app.services import admin_service, plex_service, server_settings, tmdb_service

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/stats", response_model=AdminStats, operation_id="admin_stats")
async def admin_stats(
    _: User = Depends(get_admin_user), db: AsyncSession = Depends(get_db)
) -> AdminStats:
    """Server-wide numbers: accounts, parties, titles, scores, syncs, links and keys."""
    return await admin_service.stats(db)


# ------------------------------------------------------------------------- users


@router.get("/users", response_model=AdminUserPage, operation_id="admin_list_users")
async def admin_list_users(
    q: str = Query(default="", max_length=200, description="Filter by email or name"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    _: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> AdminUserPage:
    """Every account, newest first, with how many parties each is in."""
    return await admin_service.list_users(db, q=q, offset=offset, limit=limit)


@router.post(
    "/users",
    response_model=AdminUserRead,
    status_code=status.HTTP_201_CREATED,
    operation_id="admin_create_user",
)
async def admin_create_user(
    payload: AdminUserCreate,
    _: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> AdminUserRead:
    """Create an account (works with registration turned off), optionally as an admin."""
    return await admin_service.create_user(db, payload)


@router.patch("/users/{user_id}", response_model=AdminUserRead, operation_id="admin_update_user")
async def admin_update_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdate,
    me: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> AdminUserRead:
    """Change someone's email, name or password, turn their account off or on, or grant or
    remove the admin role. Only the fields you send change. You can't demote or turn off
    yourself."""
    user = await admin_service.get_user(db, user_id)
    return await admin_service.update_user(db, me, user, payload)


@router.delete(
    "/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="admin_delete_user"
)
async def admin_delete_user(
    user_id: uuid.UUID,
    me: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Delete an account and its API keys. Their spots in parties become placeholders that
    keep their scores; a party they led alone passes to its oldest member with an account."""
    user = await admin_service.get_user(db, user_id)
    await admin_service.delete_user(db, me, user)
    return Response(status_code=204)


# --------------------------------------------------------------------- parties


@router.get("/parties", response_model=list[AdminPartyRead], operation_id="admin_list_parties")
async def admin_list_parties(
    q: str = Query(default="", max_length=200, description="Filter by party name"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> list[AdminPartyRead]:
    """Every party, newest first. Admins open and change any of them with the regular party
    tools (get_party, update_party, delete_party, add_member, ...)."""
    return await admin_service.list_parties(db, q=q, offset=offset, limit=limit)


# -------------------------------------------------------------------- settings


@router.get("/settings", response_model=ServerSettingsRead, operation_id="admin_get_settings")
async def admin_get_settings(
    _: User = Depends(get_admin_user), db: AsyncSession = Depends(get_db)
) -> ServerSettingsRead:
    """Registration, guest link limit, TMDB, Notion and the server-wide Plex: the value in
    effect and whether it comes from the dashboard or the environment. Secrets are never
    shown, only whether one is set."""
    return await server_settings.read(db)


@router.patch(
    "/settings", response_model=ServerSettingsRead, operation_id="admin_update_settings"
)
async def admin_update_settings(
    payload: ServerSettingsUpdate,
    me: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> ServerSettingsRead:
    """Override environment settings. Only the fields you send change; null (or "") clears
    the dashboard value so the environment's applies again."""
    return await server_settings.update(db, me, payload)


@router.post("/settings/plex/test", response_model=PlexStatus, operation_id="admin_test_plex")
async def admin_test_plex(_: User = Depends(get_admin_user)) -> PlexStatus:
    """Check the server-wide Plex connection and list its movie and TV libraries."""
    shared = server_settings.current()
    if not (shared.plex_url and shared.plex_token):
        return PlexStatus(ok=False, error="Set the server-wide Plex URL and token first")
    return await plex_service.status(None, url=shared.plex_url, token=shared.plex_token)


@router.post(
    "/settings/tmdb/test", response_model=IntegrationCheck, operation_id="admin_test_tmdb"
)
async def admin_test_tmdb(_: User = Depends(get_admin_user)) -> IntegrationCheck:
    """Check that TMDB accepts the API key in effect."""
    try:
        return IntegrationCheck(ok=True, detail=await tmdb_service.check())
    except Upstream as exc:
        return IntegrationCheck(ok=False, detail=exc.detail)
