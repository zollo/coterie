"""Liveness/readiness endpoints and build info."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.config import settings
from app.db import get_db
from app.models.user import User
from app.schemas.meta import BuildInfo, PublicConfig
from app.schemas.party import ServiceRead
from app.services import server_settings, tmdb_service
from app.services.catalog import SERVICES

router = APIRouter(tags=["health"])


@router.get("/health", operation_id="health")
async def health() -> dict:
    """Liveness — always cheap, no dependencies."""
    return {"status": "ok", "env": settings.env}


@router.get("/health/ready", operation_id="readiness")
async def readiness(response: Response, db: AsyncSession = Depends(get_db)) -> dict:
    """Readiness — checks the database; 503 when it is unreachable."""
    db_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
        response.status_code = 503
    return {"database": db_ok}


@router.get("/build-info", response_model=BuildInfo, tags=["meta"], operation_id="build_info")
async def build_info(_: User = Depends(get_current_user)) -> BuildInfo:
    """Current build plus the URLs integrations need. Requires authentication."""
    base = settings.public_url.rstrip("/")
    return BuildInfo(
        version=settings.app_version,
        git_commit=settings.git_commit,
        build_time=settings.build_time,
        environment=settings.env,
        public_url=base,
        api_docs_url=f"{base}/docs",
        openapi_url=f"{base}/openapi.json",
    )


@router.get("/config", response_model=PublicConfig, tags=["meta"], operation_id="public_config")
async def public_config(
    server: server_settings.Effective = Depends(server_settings.refresh),
) -> PublicConfig:
    """What this server supports (optional integrations, limits). Public."""
    return PublicConfig(
        tmdb_enabled=tmdb_service.configured(),
        notion_api_enabled=bool(server.notion_token),
        plex_shared=bool(server.plex_url and server.plex_token),
        registration_enabled=server.allow_registration,
        max_import_kb=settings.max_import_kb,
        max_guest_link_hours=server.max_guest_link_hours,
    )


@router.get(
    "/services", response_model=list[ServiceRead], tags=["meta"], operation_id="list_services"
)
async def list_services() -> list[ServiceRead]:
    """Streaming services a party can pick (keys go in a party's `services`). Public."""
    return [ServiceRead(key=s.key, label=s.label) for s in SERVICES.values()]
