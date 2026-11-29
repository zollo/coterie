"""Streaming services a party can pick from.

`tmdb` is the TMDB watch-provider id, used to keep "something new" picks to services
the party actually has. Plex is the party's own server (see plex_service).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Service:
    key: str
    label: str
    tmdb: int | None = None


SERVICES: dict[str, Service] = {
    s.key: s
    for s in (
        Service("netflix", "Netflix", 8),
        Service("prime", "Prime Video", 9),
        Service("hulu", "Hulu", 15),
        Service("max", "Max", 1899),
        Service("disney", "Disney+", 337),
        Service("apple", "Apple TV+", 350),
        Service("paramount", "Paramount+", 531),
        Service("peacock", "Peacock", 386),
        Service("plex", "Plex"),
        Service("rental", "Rent / buy"),
        Service("theater", "Theater"),
        Service("other", "Other"),
    )
}

# Names seen in imports (e.g. the Notion tracker's "Service" select) -> key.
_ALIASES = {
    "amazon": "prime",
    "amazon prime": "prime",
    "prime": "prime",
    "prime video": "prime",
    "hbo": "max",
    "hbo max": "max",
    "max": "max",
    "disney plus": "disney",
    "disney+": "disney",
    "apple tv": "apple",
    "apple tv+": "apple",
    "appletv": "apple",
    "paramount": "paramount",
    "paramount+": "paramount",
    "paramount plus": "paramount",
    "rental": "rental",
    "rent": "rental",
    "vod": "rental",
    "cinema": "theater",
    "theatre": "theater",
}


def normalize_service(value: str | None) -> str | None:
    """Map a free-form service name to a key of SERVICES (None when empty)."""
    if not value or not value.strip():
        return None
    v = value.strip().lower()
    if v in SERVICES:
        return v
    if v in _ALIASES:
        return _ALIASES[v]
    for s in SERVICES.values():
        if s.label.lower() == v:
            return s.key
    return "other"
