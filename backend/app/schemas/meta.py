"""Reference data and build info schemas."""
from __future__ import annotations

from pydantic import BaseModel


class BuildInfo(BaseModel):
    version: str
    git_commit: str
    build_time: str
    environment: str
    public_url: str
    api_docs_url: str
    openapi_url: str


class PublicConfig(BaseModel):
    """What the SPA needs to know before it talks to the API (no auth)."""

    tmdb_enabled: bool
    notion_api_enabled: bool
    # A server-wide Plex is set up for parties that don't connect their own.
    plex_shared: bool = False
    registration_enabled: bool = True
    max_import_kb: int
    max_guest_link_hours: int
