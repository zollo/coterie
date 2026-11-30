"""Custom Plex integration: a party leader connects their own Plex Media Server
(base URL + X-Plex-Token), or the party uses the server-wide one an admin set up
(PLEX_URL/PLEX_TOKEN or the dashboard); the party's own wins. Coterie then reads its
movie and TV libraries to search titles for the deck and to roll "something new" from
what's actually on the server.

The token is stored encrypted (core/security.encrypt_secret) and never returned.
Library listings are cached in-process for a few minutes per party.
"""
from __future__ import annotations

import time
import uuid

import httpx2

from app.core.errors import Upstream
from app.core.security import decrypt_secret
from app.models.party import EntryKind, Party
from app.schemas.party import Candidate, PlexStatus
from app.services import server_settings

TIMEOUT = httpx2.Timeout(10.0)
CACHE_SECONDS = 300
MAX_ITEMS = 20_000

# Tests swap in an httpx2.MockTransport.
transport: httpx2.AsyncBaseTransport | None = None

_cache: dict[uuid.UUID, tuple[float, str, list[Candidate]]] = {}


def _own(party: Party) -> bool:
    return bool(party.plex_url and party.plex_token_enc)


def uses_server_default(party: Party) -> bool:
    """No Plex of its own, but the server has one for everyone."""
    shared = server_settings.current()
    return not _own(party) and bool(shared.plex_url and shared.plex_token)


def configured(party: Party) -> bool:
    return _own(party) or uses_server_default(party)


def _connection(party: Party) -> tuple[str | None, str | None]:
    """(base URL, token) for the party: its own Plex, else the server-wide one."""
    if _own(party):
        return party.plex_url, decrypt_secret(party.plex_token_enc)
    shared = server_settings.current()
    return shared.plex_url or None, shared.plex_token or None


def _client(
    party: Party | None, url: str | None = None, token: str | None = None
) -> httpx2.AsyncClient:
    if party is not None:
        url, token = _connection(party)
    if not url or not token:
        raise Upstream("Plex isn't connected (or its token needs to be entered again)")
    return httpx2.AsyncClient(
        base_url=url,
        timeout=TIMEOUT,
        transport=transport,
        headers={
            "Accept": "application/json",
            "X-Plex-Token": token,
            "X-Plex-Product": "Coterie",
            "X-Plex-Client-Identifier": f"coterie-{party.id}" if party else "coterie-server",
        },
    )


async def _get(client: httpx2.AsyncClient, path: str, **params) -> dict:
    try:
        resp = await client.get(path, params=params or None)
    except httpx2.HTTPError as exc:
        raise Upstream(f"Couldn't reach the Plex server ({type(exc).__name__})") from None
    if resp.status_code == 401:
        raise Upstream("Plex refused the token")
    if resp.status_code >= 400:
        raise Upstream(f"Plex answered {resp.status_code}")
    try:
        return resp.json().get("MediaContainer", {}) or {}
    except ValueError:
        raise Upstream("Plex sent something that isn't JSON") from None


def _candidate(item: dict) -> Candidate | None:
    kind = {"movie": EntryKind.movie, "show": EntryKind.tv}.get(item.get("type", ""))
    title = (item.get("title") or "").strip()
    if kind is None or not title:
        return None
    duration = item.get("duration")
    return Candidate(
        source="plex",
        kind=kind,
        title=title[:300],
        year=item.get("year") if isinstance(item.get("year"), int) else None,
        overview=(item.get("summary") or "")[:1000],
        service="plex",
        plex_key=str(item.get("ratingKey") or "")[:64] or None,
        runtime_minutes=round(duration / 60000) if isinstance(duration, int) and duration else None,
    )


async def status(
    party: Party | None, *, url: str | None = None, token: str | None = None
) -> PlexStatus:
    """Check a connection: a party's, or (party None) the given URL and token."""
    try:
        async with _client(party, url, token) as client:
            root = await _get(client, "/")
            sections = await _get(client, "/library/sections")
    except Upstream as exc:
        return PlexStatus(ok=False, error=exc.detail)
    libs = [
        f"{d.get('title')} ({d.get('type')})"
        for d in sections.get("Directory", []) or []
        if d.get("type") in ("movie", "show")
    ]
    return PlexStatus(ok=True, server_name=root.get("friendlyName"), libraries=libs)


async def library(party: Party) -> list[Candidate]:
    """Every movie and show on the server (cached)."""
    url, token = _connection(party)
    stamp = f"{url}|{hash(token)}"
    hit = _cache.get(party.id)
    if hit and hit[1] == stamp and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[2]
    items: list[Candidate] = []
    async with _client(party) as client:
        sections = await _get(client, "/library/sections")
        for d in sections.get("Directory", []) or []:
            if d.get("type") not in ("movie", "show"):
                continue
            body = await _get(client, f"/library/sections/{d.get('key')}/all")
            for item in body.get("Metadata", []) or []:
                c = _candidate(item)
                if c is not None:
                    items.append(c)
                if len(items) >= MAX_ITEMS:
                    break
    _cache[party.id] = (time.monotonic(), stamp, items)
    return items


async def search(party: Party, query: str, limit: int = 10) -> list[Candidate]:
    from app.services.entry_service import title_key

    q = title_key(query)
    if not q:
        return []
    items = await library(party)
    starts = [c for c in items if title_key(c.title).startswith(q)]
    contains = [c for c in items if q in title_key(c.title) and c not in starts]
    return (starts + contains)[:limit]
