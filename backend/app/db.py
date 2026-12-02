"""Database engine, session factory, and the declarative base."""
from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase
from zollo_platform.db import Database

from app.config import settings

# NullPool when DB_NULL_POOL is set (tests) and always for SQLite.
database = Database(settings.database_url, null_pool=settings.db_null_pool)
engine = database.engine
AsyncSessionLocal = database.sessions
# FastAPI dependency yielding a database session.
get_db = database.get_db


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""
