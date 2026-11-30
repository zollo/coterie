"""TMDB (optional: TMDB_API_KEY, or set by an admin): title search, posters, and
"something new" picks limited to the streaming services a party has (TMDB watch providers)."""
from __future__ import annotations

import httpx2

from app.core.errors import Upstream
from app.models.party import Entry, EntryKind, Party
from app.schemas.party import Candidate
from app.services import server_settings
from app.services.catalog import SERVICES

API = "https://api.themoviedb.org/3"
IMAGES = "https://image.tmdb.org/t/p/w500"
TIMEOUT = httpx2.Timeout(10.0)

# Tests swap in an httpx2.MockTransport; and the RNG for discover pages.
transport: httpx2.AsyncBaseTransport | None = None


def configured() -> bool:
    return bool(server_settings.current().tmdb_api_key)


def _client() -> httpx2.AsyncClient:
    key = server_settings.current().tmdb_api_key
    headers = {"Accept": "application/json"}
    params = {}
    if key.startswith("eyJ"):  # v4 read access token
        headers["Authorization"] = f"Bearer {key}"
    else:
        params["api_key"] = key
    return httpx2.AsyncClient(
        base_url=API, timeout=TIMEOUT, headers=headers, params=params, transport=transport
    )


async def _get(client: httpx2.AsyncClient, path: str, **params) -> dict:
    try:
        resp = await client.get(path, params=params)
    except httpx2.HTTPError as exc:
        raise Upstream(f"Couldn't reach TMDB ({type(exc).__name__})") from None
    if resp.status_code >= 400:
        raise Upstream(f"TMDB answered {resp.status_code}")
    return resp.json()


def _year(value: str | None) -> int | None:
    if value and len(value) >= 4 and value[:4].isdigit():
        return int(value[:4])
    return None


def _candidate(item: dict, kind: EntryKind | None = None) -> Candidate | None:
    media = item.get("media_type")
    if kind is None:
        kind = {"movie": EntryKind.movie, "tv": EntryKind.tv}.get(media or "")
    if kind is None:
        return None
    title = item.get("title") or item.get("name")
    if not title:
        return None
    poster = item.get("poster_path")
    return Candidate(
        source="tmdb",
        kind=kind,
        title=title[:300],
        year=_year(item.get("release_date") or item.get("first_air_date")),
        overview=(item.get("overview") or "")[:1000],
        poster_url=f"{IMAGES}{poster}" if poster else None,
        tmdb_id=item.get("id"),
    )


async def search(query: str, limit: int = 10) -> list[Candidate]:
    async with _client() as client:
        body = await _get(client, "/search/multi", query=query, include_adult="false")
    out = [c for c in (_candidate(i) for i in body.get("results", [])) if c]
    return out[:limit]


async def discover(party: Party, kind: str) -> list[Candidate]:
    """Popular, well-rated titles on the party's services (any service if none set)."""
    from app.services.entry_service import rng

    providers = [str(SERVICES[s].tmdb) for s in party.services or [] if SERVICES[s].tmdb]
    kinds = [EntryKind.movie, EntryKind.tv] if kind == "any" else [EntryKind(kind)]
    out: list[Candidate] = []
    async with _client() as client:
        for k in kinds:
            params = {
                "sort_by": "popularity.desc",
                "vote_count.gte": "150",
                "page": str(rng.randint(1, 5)),
                "watch_region": server_settings.current().tmdb_region,
            }
            if providers:
                params["with_watch_providers"] = "|".join(providers)
            body = await _get(client, f"/discover/{'movie' if k == EntryKind.movie else 'tv'}",
                              **params)
            out.extend(c for c in (_candidate(i, k) for i in body.get("results", [])) if c)
    return out


async def decorate(c: Candidate) -> None:
    """Fill in a poster (and TMDB id) for a candidate from elsewhere, e.g. Plex."""
    try:
        match = await lookup(c.kind, c.title, c.year)
    except Upstream:
        return
    if match:
        c.poster_url = c.poster_url or match.poster_url
        c.tmdb_id = c.tmdb_id or match.tmdb_id
        c.overview = c.overview or match.overview


async def lookup(kind: EntryKind, title: str, year: int | None) -> Candidate | None:
    path = "/search/movie" if kind == EntryKind.movie else "/search/tv"
    params = {"query": title, "include_adult": "false"}
    if year:
        params["year" if kind == EntryKind.movie else "first_air_date_year"] = str(year)
    async with _client() as client:
        body = await _get(client, path, **params)
        results = body.get("results", [])
        if not results and year:  # the tracker's year is sometimes off by one
            params.pop("year", None)
            params.pop("first_air_date_year", None)
            results = (await _get(client, path, **params)).get("results", [])
    return _candidate(results[0], kind) if results else None


async def enrich(entries: list[Entry], limit: int = 100) -> int:
    """Look up posters for entries that have none. Returns how many were filled in."""
    filled = 0
    for entry in [e for e in entries if not e.poster_url][:limit]:
        try:
            match = await lookup(entry.kind, entry.title, entry.year)
        except Upstream:
            break
        if match and match.poster_url:
            entry.poster_url = match.poster_url
            entry.tmdb_id = entry.tmdb_id or match.tmdb_id
            filled += 1
    return filled


async def check() -> str:
    """One cheap authenticated call with the key in effect; raises Upstream on failure."""
    if not configured():
        raise Upstream("No TMDB API key is set")
    async with _client() as client:
        await _get(client, "/configuration")
    return "TMDB accepted the API key"
