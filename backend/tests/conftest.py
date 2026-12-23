"""Test fixtures: the real app against a throwaway SQLite database."""
from __future__ import annotations

import asyncio
import os
import tempfile

import bcrypt

# Must be set before the app (and its settings/engine) is imported.
_DB_DIR = tempfile.mkdtemp(prefix="coterie-test-")
# COTERIE_TEST_DATABASE_URL runs the suite against a real Postgres instead.
os.environ["DATABASE_URL"] = os.environ.get(
    "COTERIE_TEST_DATABASE_URL", f"sqlite+aiosqlite:///{_DB_DIR}/test.db"
)
os.environ["DB_NULL_POOL"] = "true"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-hs256"
os.environ["TMDB_API_KEY"] = ""
os.environ["NOTION_TOKEN"] = ""
os.environ["ADMIN_EMAILS"] = "Admin@Example.com, other-admin@example.com"

# Hash at bcrypt's lowest cost: the default takes ~0.2 s per sign-up and sign-in, which was
# most of the suite's run time.
_gensalt = bcrypt.gensalt
bcrypt.gensalt = lambda rounds=4, prefix=b"2b": _gensalt(4, prefix)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.models  # noqa: E402,F401
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


async def _reset_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)


@pytest.fixture
def client():
    asyncio.run(_reset_db())
    with TestClient(app) as c:
        yield c


def register(
    client: TestClient, email: str, password: str = "password-123", name: str = ""
) -> dict[str, str]:
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": name or email.split("@")[0]},
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def alice(client) -> dict[str, str]:
    return register(client, "alice@example.com")


@pytest.fixture
def bob(client) -> dict[str, str]:
    return register(client, "bob@example.com")


@pytest.fixture
def admin(client) -> dict[str, str]:
    return register(client, "admin@example.com")


@pytest.fixture
def party(client, alice) -> str:
    """A party led by alice (services: netflix, plex)."""
    resp = client.post(
        "/api/parties", json={"name": "Movie Night", "services": ["netflix", "plex"]}, headers=alice
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]
