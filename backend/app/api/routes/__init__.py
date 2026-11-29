"""Aggregate API router, mounted at /api."""
from fastapi import APIRouter

from app.api.routes import api_keys, auth, entries, health, parties, sync

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(parties.router)
api_router.include_router(parties.invites_router)
api_router.include_router(entries.router)
api_router.include_router(sync.router)
api_router.include_router(api_keys.router)
