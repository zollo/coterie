"""Password hashing, session and guest JWTs, API keys, magic links, secrets at rest.

Passwords, session JWTs, API keys and the at-rest encryption come from
zollo_platform; guest tokens and magic-link tokens are Coterie's own.
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

import jwt
from zollo_platform.secretbox import SecretBox
from zollo_platform.security import ApiKeys, TokenIssuer, hash_password, verify_password

from app.config import settings

# Personal API keys (REST and MCP) start with this, so they're easy to spot and
# can't be confused with a session JWT.
API_KEY_PREFIX = "cot_"

api_keys = ApiKeys(API_KEY_PREFIX)
_tokens = TokenIssuer(
    settings.secret_key,
    algorithm=settings.jwt_algorithm,
    expire_minutes=settings.access_token_expire_minutes,
)

__all__ = [
    "API_KEY_PREFIX",
    "GUEST_TOKEN_TYPE",
    "INVITE_PREFIX",
    "create_access_token",
    "create_guest_token",
    "decode_access_token",
    "decrypt_secret",
    "encrypt_secret",
    "generate_api_key",
    "generate_invite_token",
    "hash_api_key",
    "hash_password",
    "hash_token",
    "is_api_key",
    "verify_password",
]


def create_access_token(subject: str | uuid.UUID, extra: dict[str, Any] | None = None) -> str:
    return _tokens.create(subject, extra)


def decode_access_token(token: str) -> dict[str, Any]:
    return _tokens.decode(token)


generate_api_key = api_keys.generate
hash_api_key = api_keys.hash
is_api_key = api_keys.is_key

# ------------------------------------------------------------------ guests & links

INVITE_PREFIX = "cti_"
GUEST_TOKEN_TYPE = "guest"


def generate_invite_token() -> str:
    return INVITE_PREFIX + secrets.token_urlsafe(24)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_guest_token(member_id: uuid.UUID, party_id: uuid.UUID, expires_at: datetime) -> str:
    """A bearer token for a guest member: only valid for their party, until the link expires."""
    payload = {
        "sub": str(member_id),
        "typ": GUEST_TOKEN_TYPE,
        "pid": str(party_id),
        "iat": datetime.now(UTC),
        "exp": expires_at,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


# ------------------------------------------------------------- secrets at rest

# Keeps the context Coterie has always used, so stored Plex/Notion tokens stay readable.
_box = SecretBox(settings.secret_key, context="coterie-at-rest")


def encrypt_secret(value: str) -> str:
    """Encrypt a third-party secret (e.g. a Plex token) with a key derived from SECRET_KEY."""
    return _box.encrypt(value)


def decrypt_secret(value: str | None) -> str | None:
    """The secret, or None when there is none or SECRET_KEY was rotated (re-enter it)."""
    return _box.decrypt(value)
