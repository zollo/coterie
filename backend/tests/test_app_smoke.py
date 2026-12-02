"""Smoke test: the FastAPI app builds and its schema generates."""
from __future__ import annotations


def test_app_and_openapi_build():
    from app.main import app

    assert app.title == "Coterie"
    paths = app.openapi()["paths"]
    assert "/api/health" in paths
    assert "/api/parties" in paths
    assert "/api/parties/{party_id}/entries" in paths
    assert "/api/parties/{party_id}/sessions/{session_id}/presence" in paths
    # Previewing a magic link works anonymously.
    assert {} in paths["/api/invites/{token}"]["get"].get("security", [{}])


def test_database_url_escapes_credentials():
    from sqlalchemy.engine import make_url

    from app.config import Settings

    s = Settings(DATABASE_URL=None, POSTGRES_PASSWORD="p@ss:w/rd%", POSTGRES_HOST="db")
    url = make_url(s.database_url)
    assert url.password == "p@ss:w/rd%"
    assert url.host == "db"
    assert make_url(s.sync_database_url).drivername == "postgresql+psycopg2"


def test_production_refuses_placeholder_secret():
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError):
        Settings(COTERIE_ENV="production", SECRET_KEY="change-me")
    assert Settings(COTERIE_ENV="production", SECRET_KEY="x" * 64).env == "production"


def test_metrics_label_full_route_templates(client):
    """Prometheus /metrics labels requests by their full route template (with /api)."""
    client.get("/api/parties/00000000-0000-0000-0000-000000000000")
    metrics = client.get("/metrics").text
    assert 'route="/api/parties/{party_id}"' in metrics
