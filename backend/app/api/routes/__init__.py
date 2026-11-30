"""Aggregate API router, mounted at /api."""
from fastapi import APIRouter, Depends

from app.api.routes import admin, api_keys, auth, entries, health, parties, sync
from app.services import server_settings

api_router = APIRouter(prefix="/api")
# Health probes stay free of database reads; everything else loads the server settings
# (admin-dashboard overrides of the environment) for the request first.
api_router.include_router(health.router)
_with_settings = [Depends(server_settings.refresh)]
for _router in (
    auth.router,
    parties.router,
    parties.invites_router,
    entries.router,
    sync.router,
    api_keys.router,
    admin.router,
):
    api_router.include_router(_router, dependencies=_with_settings)
