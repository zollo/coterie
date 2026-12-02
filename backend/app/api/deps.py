"""Shared FastAPI dependencies: authentication (users, API keys and guests).

The user dependencies come from zollo_platform.auth; guests (magic-link tokens) are
Coterie's own and go through `get_actor`.
"""
from __future__ import annotations

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from zollo_platform.auth import BearerAuth, credentials_error

from app.core.security import is_api_key
from app.db import get_db
from app.services import party_service, user_service
from app.services.party_service import Actor

auth = BearerAuth(
    get_db=get_db,
    resolve_token=user_service.resolve_token,
    is_api_key=is_api_key,
    description=(
        "A session token from POST /api/auth/login, a personal API key (cot_…), "
        "or a guest token from a magic link."
    ),
)
bearer_scheme = auth.scheme

# The caller; 401 without a valid session token or API key.
get_current_user = auth.get_current_user
# The caller signed in with email + password: API keys are refused, so a leaked key
# can't mint more keys or change the account's password.
get_session_user = auth.get_session_user
# The caller if a valid bearer token was sent, else None.
get_optional_user = auth.get_optional_user
# Admins only (403 otherwise).
get_admin_user = auth.get_admin_user


async def get_actor(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> Actor:
    """The caller: a user (session token or API key) or a guest (magic-link token)."""
    if creds is None or not creds.credentials:
        raise credentials_error()
    user = await user_service.resolve_token(db, creds.credentials)
    if user is not None:
        return Actor(user=user)
    guest = await party_service.resolve_guest(db, creds.credentials)
    if guest is not None:
        return Actor(guest=guest)
    raise credentials_error()


async def get_optional_actor(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> Actor:
    if creds is None or not creds.credentials:
        return Actor()
    user = await user_service.resolve_token(db, creds.credentials)
    if user is not None:
        return Actor(user=user)
    guest = await party_service.resolve_guest(db, creds.credentials)
    return Actor(guest=guest)
