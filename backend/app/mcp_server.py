"""MCP server, served over streamable HTTP at /mcp.

The tools are generated from the REST API's own OpenAPI schema when the app starts:
every operation becomes a tool named after its `operationId`, with an input schema
built from its path/query parameters and request body, and a call to a tool runs the
real REST route in-process (same validation, permissions and errors). Adding or
changing a route changes the MCP server with no extra code. Operations that make
no sense for an AI client are listed in `EXCLUDED` with the reason;
`tests/test_mcp.py` fails if an entry there goes stale, and CI fails if
`docs/mcp-tools.json` (the published tool list) differs from what the code serves.

Auth: `Authorization: Bearer <API key>` (a session token works too), or `?key=<API
key>` on the URL for clients that only take a URL. The transport is stateless (JSON
responses, no session affinity), so any number of backend replicas can serve it.
"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from zollo_platform import mcp as platform_mcp
from zollo_platform.mcp import MCP_PATH, OpenAPIMCP, Operation, ToolOptions, tools_document

from app.config import settings
from app.db import AsyncSessionLocal
from app.models.user import User
from app.services import user_service

__all__ = [
    "EXCLUDED",
    "INSTRUCTIONS",
    "MCP_PATH",
    "SERVER_NAME",
    "Operation",
    "build_operations",
    "create_mcp",
    "tools_document",
]

SERVER_NAME = "coterie"

INSTRUCTIONS = """\
Coterie tracks what a group of friends (a "party") watches together: rankings (each
member scores movies and TV seasons 0-10), the deck (their queue, with upvotes), random
picks, and a synced countdown for pressing play together. These tools act as the user who
owns the API key.

* Start with list_parties; every other call takes a party_id.
* list_entries gives the rankings (status=watched) and the deck (status=deck), with every
  member's score and the average. add_entry puts a title on the deck, or straight into the
  rankings with status "watched"; TV entries are per season unless the party allows
  whole-series rankings.
* rate_entry sets the caller's score (0 = didn't watch / fell asleep, 10 = all-time great).
* random_pick suggests what's next: mode "deck", or "discover" for something unseen.
* Only party leaders can change settings, members, magic links and imports.
* Admins also get the admin_* tools (accounts, server settings, statistics) and can
  manage any party with the regular tools, as if they led it.
"""

# Operations that are not exposed as tools, and why. Everything else is.
EXCLUDED: dict[str, str] = {
    "health": "Infrastructure probe.",
    "readiness": "Infrastructure probe.",
    "login": "MCP clients authenticate with an API key.",
    "register": "MCP clients authenticate with an API key.",
    "auth_config": "Only tells the sign-in page what to render.",
    "update_me": "Changing the password needs a password sign-in, not an API key.",
    "list_api_keys": "API keys can't manage API keys.",
    "create_api_key": "API keys can't manage API keys.",
    "revoke_api_key": "API keys can't manage API keys.",
    "preview_invite": "Magic links are opened by people in a browser.",
    "accept_invite": "Magic links are opened by people in a browser.",
    "sync_presence": "A browser heartbeat while someone sits on the Sync page.",
    "leave_sync": "A browser heartbeat while someone sits on the Sync page.",
}

FILE_DESCRIPTION = "The image file, base64-encoded (PNG, JPEG, WebP or GIF)."
UNAUTHORIZED = (
    "An API key is required: send 'Authorization: Bearer cot_…'. "
    "Create one in Coterie under Account → AI tools."
)
_OPTIONS = ToolOptions(excluded=EXCLUDED, file_description=FILE_DESCRIPTION)


def build_operations(spec: dict[str, Any]) -> dict[str, Operation]:
    """The tools generated from an OpenAPI spec, keyed by operationId."""
    return platform_mcp.build_operations(spec, _OPTIONS)


async def _resolve_user(token: str) -> User | None:
    async with AsyncSessionLocal() as db:
        return await user_service.resolve_token(db, token)


def create_mcp(app: FastAPI) -> OpenAPIMCP:
    """Coterie's MCP server for `app` (call `.mount()` once the API routes are added)."""
    return OpenAPIMCP(
        app,
        name=SERVER_NAME,
        title="Coterie",
        version=settings.app_version,
        instructions=INSTRUCTIONS,
        website_url=settings.public_url,
        excluded=EXCLUDED,
        resolve_user=_resolve_user,
        unauthorized_detail=UNAUTHORIZED,
        file_description=FILE_DESCRIPTION,
        # Uploads arrive base64-encoded inside JSON.
        max_request_body_size=settings.max_import_bytes * 2 + 64 * 1024,
    )
