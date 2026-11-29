"""Domain errors raised by the service layer; main.py maps them to HTTP responses."""
from __future__ import annotations


class CoterieError(Exception):
    status_code = 400

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class NotFound(CoterieError):
    status_code = 404


class Forbidden(CoterieError):
    status_code = 403


class Conflict(CoterieError):
    status_code = 409


class Invalid(CoterieError):
    status_code = 422


class TooLarge(CoterieError):
    status_code = 413


class Upstream(CoterieError):
    """A service Coterie called (Plex, TMDB, Notion) failed or sent something unreadable."""

    status_code = 502
