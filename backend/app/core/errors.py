"""Domain errors raised by the service layer; main.py maps them to HTTP responses.

The classes are the Zollo Platform ones (zollo_platform.errors); CoterieError is the base.
`Upstream` (502) is for a service Coterie called (Plex, TMDB, Notion) that failed or sent
something unreadable.
"""
from __future__ import annotations

from zollo_platform.errors import AppError as CoterieError
from zollo_platform.errors import Conflict, Forbidden, Invalid, NotFound, TooLarge, Upstream

__all__ = ["Conflict", "CoterieError", "Forbidden", "Invalid", "NotFound", "TooLarge", "Upstream"]
