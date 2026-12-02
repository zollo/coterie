"""Coterie FastAPI application: REST API at /api, MCP server at /mcp."""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from zollo_platform.errors import install_error_handler
from zollo_platform.mcp import MCP_PATH
from zollo_platform.observability import install_observability

from app.api.routes import api_router
from app.config import settings
from app.db import AsyncSessionLocal
from app.mcp_server import create_mcp
from app.services import user_service

DESCRIPTION = """\
Coterie helps a group (a *party*) rank, queue and coordinate what they watch together.

* **Parties** have a leader, members, and temporary guests who join through magic links.
* **Rankings**: every member scores watched movies and TV seasons from 0 to 10.
* **Deck**: the party's queue; members add to it and upvote.
* **Random Select** draws the next title from the deck, or something nobody has seen.
* **Sync**: a ready check and a shared countdown, so everyone presses play together.

Sign up or sign in with `POST /api/auth/register` / `POST /api/auth/login`, then send
`Authorization: Bearer <token>`. For scripts and AI tools, create a personal API key
(`cot_…`) under AI tools in the app. The same operations are **MCP tools** over streamable
HTTP at `/mcp`, generated from this schema and named after each `operationId`.
"""


async def _bootstrap_admin() -> None:
    if not settings.bootstrap_admin_email.strip():
        return
    try:
        async with AsyncSessionLocal() as db:
            await user_service.ensure_bootstrap_admin(db)
    except Exception:  # don't keep the API down over it; it's retried on the next start
        logging.getLogger(__name__).exception("Couldn't set up the bootstrap admin")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await _bootstrap_admin()
    async with mcp.lifespan():
        yield


app = FastAPI(
    title="Coterie", description=DESCRIPTION, version=settings.app_version, lifespan=lifespan
)
mcp = create_mcp(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# JSON logs with request ids, Prometheus metrics at /metrics; ?key= is redacted.
install_observability(app, service="coterie")
install_error_handler(app)

app.include_router(api_router)
mcp.mount()


@app.get("/", include_in_schema=False)
async def root() -> dict:
    return {"name": "Coterie", "version": app.version, "docs": "/docs", "mcp": MCP_PATH}
