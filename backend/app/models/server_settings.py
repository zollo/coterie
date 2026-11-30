"""Server-wide settings saved from the admin dashboard (a single row, id 1).

Every column is nullable: NULL means "use the environment variable" (see
services/server_settings.py). Secrets are Fernet-encrypted like party Plex tokens.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ServerSettings(Base):
    __tablename__ = "server_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    allow_registration: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    max_guest_link_hours: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tmdb_api_key_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    tmdb_region: Mapped[str | None] = mapped_column(String(2), nullable=True)
    notion_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    plex_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    plex_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
