"""Admins: bootstrap from env, managing any party, the dashboard API."""
from __future__ import annotations

import asyncio

import httpx2

from app.config import settings
from app.db import AsyncSessionLocal
from app.services import user_service
from tests.conftest import register
from tests.test_entries import _add, _plex


def _login(client, email, password="password-123"):
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _bootstrap():
    async def run():
        async with AsyncSessionLocal() as db:
            return await user_service.ensure_bootstrap_admin(db)

    return asyncio.run(run())


def test_bootstrap_admin_from_env(client, monkeypatch):
    assert _bootstrap() is None  # nothing configured
    monkeypatch.setattr(settings, "bootstrap_admin_email", "Root@Example.com")
    assert _bootstrap() is None  # no password: not created
    monkeypatch.setattr(settings, "bootstrap_admin_password", "a-long-bootstrap-password")
    monkeypatch.setattr(settings, "bootstrap_admin_name", "Root")
    assert _bootstrap() == "created"
    assert _bootstrap() == "present"
    me = client.get("/api/auth/me", headers=_login(client, "root@example.com",
                                                    "a-long-bootstrap-password")).json()
    assert me["is_admin"] is True and me["display_name"] == "Root"

    # An existing account with that email is promoted, and its password is left alone.
    register(client, "carol@example.com")
    monkeypatch.setattr(settings, "bootstrap_admin_email", "carol@example.com")
    assert _bootstrap() == "promoted"
    carol = _login(client, "carol@example.com")
    assert client.get("/api/auth/me", headers=carol).json()["is_admin"] is True


def test_non_admins_cant_use_the_dashboard(client, alice):
    for method, path in [("get", "/api/admin/stats"), ("get", "/api/admin/users"),
                         ("get", "/api/admin/settings"), ("get", "/api/admin/parties")]:
        assert getattr(client, method)(path, headers=alice).status_code == 403


def test_admin_manages_any_party(client, alice, bob, admin, party):
    # Not a member, but an admin: sees and runs the party like a leader.
    got = client.get(f"/api/parties/{party}", headers=admin).json()
    assert got["can_manage"] is True and got["admin_view"] is True
    assert got["me"]["role"] == "leader"
    assert all(m["email"] for m in got["members"])
    resp = client.patch(f"/api/parties/{party}", json={"name": "Renamed"}, headers=admin)
    assert resp.status_code == 200 and resp.json()["name"] == "Renamed"
    resp = client.post(f"/api/parties/{party}/members", json={"display_name": "Gran"},
                       headers=admin)
    assert resp.status_code == 201
    assert client.post(f"/api/parties/{party}/invites", json={"role": "guest"},
                       headers=admin).status_code == 201

    # It can add titles (with no author) but has no seat to rate, vote or sync from.
    entry = client.post(f"/api/parties/{party}/entries",
                        json={"kind": "movie", "title": "Heat", "status": "watched"},
                        headers=admin)
    assert entry.status_code == 201 and entry.json()["added_by_id"] is None
    eid = entry.json()["id"]
    resp = client.put(f"/api/parties/{party}/entries/{eid}/ratings/me", json={"score": 8},
                      headers=admin)
    assert resp.status_code == 403 and "join" in resp.json()["detail"]
    assert client.post(f"/api/parties/{party}/sessions", json={"entry_id": eid},
                       headers=admin).status_code == 403
    # Not saved as a member, and not in their own party list.
    members = client.get(f"/api/parties/{party}", headers=alice).json()["members"]
    assert [m["display_name"] for m in members] == ["alice", "Gran"]
    assert client.get("/api/parties", headers=admin).json() == []

    # An admin who is a plain member gets leader rights too.
    bob_admin = register(client, "other-admin@example.com")
    client.post(f"/api/parties/{party}/members", json={"email": "other-admin@example.com"},
                headers=alice)
    got = client.get(f"/api/parties/{party}", headers=bob_admin).json()
    assert got["me"]["role"] == "member" and got["can_manage"] and not got["admin_view"]
    assert client.patch(f"/api/parties/{party}", json={"countdown_seconds": 9},
                        headers=bob_admin).status_code == 200

    # Others still can't.
    assert client.get(f"/api/parties/{party}", headers=bob).status_code == 404
    assert client.delete(f"/api/parties/{party}", headers=admin).status_code == 204


def test_admin_user_management(client, alice, admin, party):
    me = client.get("/api/auth/me", headers=admin).json()
    page = client.get("/api/admin/users", headers=admin).json()
    assert page["total"] == 2
    by_email = {u["email"]: u for u in page["items"]}
    assert by_email["alice@example.com"]["party_count"] == 1
    assert by_email["admin@example.com"]["admin_from_env"] is True
    assert client.get("/api/admin/users?q=ALI", headers=admin).json()["total"] == 1

    # Create, even with registration off.
    client.patch("/api/admin/settings", json={"allow_registration": False}, headers=admin)
    resp = client.post("/api/admin/users", json={"email": "Dan@Example.com",
                                                 "password": "dan-password-1",
                                                 "display_name": "Dan", "is_admin": True},
                       headers=admin)
    assert resp.status_code == 201, resp.text
    dan = resp.json()
    assert dan["email"] == "dan@example.com" and dan["is_admin"] is True
    dup = client.post("/api/admin/users", json={"email": "dan@example.com",
                                                "password": "whatever-123"}, headers=admin)
    assert dup.status_code == 409

    # Update: name, email, password, active, admin.
    resp = client.patch(f"/api/admin/users/{dan['id']}",
                        json={"display_name": "Daniel", "email": "daniel@example.com",
                              "password": "new-password-9", "is_admin": False},
                        headers=admin)
    assert resp.status_code == 200
    assert resp.json()["display_name"] == "Daniel" and resp.json()["is_admin"] is False
    daniel = _login(client, "daniel@example.com", "new-password-9")
    taken = client.patch(f"/api/admin/users/{dan['id']}", json={"email": "alice@example.com"},
                         headers=admin)
    assert taken.status_code == 409
    client.patch(f"/api/admin/users/{dan['id']}", json={"is_active": False}, headers=admin)
    assert client.get("/api/auth/me", headers=daniel).status_code == 401

    # Admins by env stay admins.
    env_id = client.post("/api/admin/users", json={"email": "other-admin@example.com",
                                                   "password": "password-123"},
                         headers=admin).json()["id"]
    resp = client.patch(f"/api/admin/users/{env_id}", json={"is_admin": False}, headers=admin)
    assert resp.status_code == 422 and "environment" in resp.json()["detail"]
    # A blank name falls back to the email's first part.
    resp = client.patch(f"/api/admin/users/{dan['id']}", json={"display_name": "  "},
                        headers=admin)
    assert resp.json()["display_name"] == "daniel"

    # Admins can't lock themselves out.
    for body in ({"is_admin": False}, {"is_active": False}):
        assert client.patch(f"/api/admin/users/{me['id']}", json=body,
                            headers=admin).status_code == 403
    assert client.delete(f"/api/admin/users/{me['id']}", headers=admin).status_code == 403


def test_deleting_a_user_keeps_their_scores(client, alice, bob, admin, party):
    client.post(f"/api/parties/{party}/members", json={"email": "bob@example.com"},
                headers=alice)
    eid = _add(client, alice, party, title="Heat", status="watched")["id"]
    client.put(f"/api/parties/{party}/entries/{eid}/ratings/me", json={"score": 9},
               headers=alice)
    alice_id = client.get("/api/auth/me", headers=alice).json()["id"]

    # Leading a party nobody else with an account is in: refused.
    solo = client.post("/api/parties", json={"name": "Solo"}, headers=alice).json()["id"]
    resp = client.delete(f"/api/admin/users/{alice_id}", headers=admin)
    assert resp.status_code == 409 and "Solo" in resp.json()["detail"]
    resp = client.delete(f"/api/parties/{solo}", headers=admin)
    assert resp.status_code == 204, resp.text

    assert client.delete(f"/api/admin/users/{alice_id}", headers=admin).status_code == 204
    assert client.delete(f"/api/admin/users/{alice_id}", headers=admin).status_code == 404
    got = client.get(f"/api/parties/{party}", headers=bob).json()
    roles = {m["display_name"]: (m["role"], m["has_account"]) for m in got["members"]}
    # alice is a placeholder now; bob, the only other account, leads the party.
    assert roles == {"alice": ("member", False), "bob": ("leader", True)}
    entry = client.get(f"/api/parties/{party}/entries/{eid}", headers=bob).json()
    assert entry["average"] == 9


def test_settings_override_the_environment(client, alice, admin, party, monkeypatch):
    got = client.get("/api/admin/settings", headers=admin).json()
    assert got["allow_registration"] == {
        "value": True, "is_set": True, "source": "environment", "secret": False,
        "env_value": True, "env_is_set": True,
    }
    assert got["tmdb_api_key"]["source"] == "unset"

    # Registration off: sign-up refuses, the sign-in page knows.
    resp = client.patch("/api/admin/settings",
                        json={"allow_registration": False, "max_guest_link_hours": 2,
                              "tmdb_api_key": "dash-key", "tmdb_region": "gb",
                              "notion_token": "ntn_dash"},
                        headers=admin)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["allow_registration"]["source"] == "dashboard"
    assert body["tmdb_api_key"] == {"value": None, "is_set": True, "source": "dashboard",
                                    "secret": True, "env_value": None, "env_is_set": False}
    assert body["updated_by"] == "admin@example.com"
    assert client.get("/api/auth/config").json()["registration_enabled"] is False
    assert client.post("/api/auth/register", json={"email": "x@example.com",
                                                   "password": "password-123"}).status_code == 403
    config = client.get("/api/config").json()
    assert config["tmdb_enabled"] and config["notion_api_enabled"]
    assert config["max_guest_link_hours"] == 2 and config["registration_enabled"] is False

    # Guest links are capped at the new limit.
    link = client.post(f"/api/parties/{party}/invites",
                       json={"role": "guest", "expires_in_hours": 48}, headers=alice).json()
    from datetime import datetime
    created = datetime.fromisoformat(link["created_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(link["expires_at"].replace("Z", "+00:00"))
    assert (expires - created).total_seconds() < 3 * 3600

    # TMDB uses the dashboard key and region.
    from app.services import tmdb_service

    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={"results": [], "images": {}})

    monkeypatch.setattr(tmdb_service, "transport", httpx2.MockTransport(handler))
    ok = client.post("/api/admin/settings/tmdb/test", headers=admin).json()
    assert ok["ok"] is True and seen[-1].url.params["api_key"] == "dash-key"
    client.post(f"/api/parties/{party}/random", json={"mode": "discover", "kind": "movie"},
                headers=alice)
    assert seen[-1].url.params["watch_region"] == "GB"

    # Clearing goes back to the environment.
    monkeypatch.setattr(settings, "tmdb_api_key", "env-key")
    resp = client.patch("/api/admin/settings",
                        json={"allow_registration": None, "tmdb_api_key": "", "tmdb_region": None},
                        headers=admin).json()
    assert resp["allow_registration"]["source"] == "environment"
    assert resp["tmdb_api_key"]["source"] == "environment"
    client.post("/api/admin/settings/tmdb/test", headers=admin)
    assert seen[-1].url.params["api_key"] == "env-key"
    assert client.get("/api/auth/config").json()["registration_enabled"] is True

    bad = client.patch("/api/admin/settings", json={"tmdb_region": "USA"}, headers=admin)
    assert bad.status_code == 422
    bad = client.patch("/api/admin/settings", json={"plex_url": "plex.lan"}, headers=admin)
    assert bad.status_code == 422


def test_server_wide_plex(client, alice, admin, party, monkeypatch):
    seen = _plex(monkeypatch)
    none = client.post("/api/admin/settings/plex/test", headers=admin).json()
    assert none["ok"] is False
    client.patch("/api/admin/settings",
                 json={"plex_url": "http://shared.lan:32400/", "plex_token": "tok"},
                 headers=admin)
    status = client.post("/api/admin/settings/plex/test", headers=admin).json()
    assert status["ok"] is True and status["server_name"] == "Zollo Plex"
    assert str(seen[-1].url).startswith("http://shared.lan:32400/")

    # A party without its own Plex uses the shared one ...
    got = client.get(f"/api/parties/{party}", headers=alice).json()
    assert got["plex_configured"] is True and got["plex_shared"] is True
    found = client.get(f"/api/parties/{party}/search?q=sev", headers=alice).json()
    assert found["results"][0]["title"] == "Severance"
    # ... and its own wins as soon as it has a URL (a missing token is an error, not a
    # silent fallback).
    client.patch(f"/api/parties/{party}", json={"plex_url": "http://own.lan:32400"},
                 headers=alice)
    got = client.get(f"/api/parties/{party}", headers=alice).json()
    assert got["plex_shared"] is False and got["plex_configured"] is False
    found = client.get(f"/api/parties/{party}/search?q=sev", headers=alice)
    assert "plex" not in found.json().get("sources", [])
    client.patch(f"/api/parties/{party}", json={"plex_token": "tok"}, headers=alice)
    got = client.get(f"/api/parties/{party}", headers=alice).json()
    assert got["plex_shared"] is False
    client.post(f"/api/parties/{party}/plex/test", headers=alice)
    assert str(seen[-1].url).startswith("http://own.lan:32400/")


def test_admin_parties_and_stats(client, alice, bob, admin, party):
    _add(client, alice, party, title="Heat", status="watched")
    _add(client, alice, party, title="Ronin")
    client.post(f"/api/parties/{party}/members", json={"display_name": "Gran"}, headers=alice)
    client.post("/api/parties", json={"name": "Bob's"}, headers=bob)

    parties = client.get("/api/admin/parties", headers=admin).json()
    assert sorted(p["name"] for p in parties) == ["Bob's", "Movie Night"]
    night = next(p for p in parties if p["name"] == "Movie Night")
    assert night["leader_email"] == "alice@example.com"
    assert (night["member_count"], night["deck_count"], night["watched_count"]) == (2, 1, 1)
    assert len(client.get("/api/admin/parties?q=night", headers=admin).json()) == 1

    stats = client.get("/api/admin/stats", headers=admin).json()
    assert (stats["users"], stats["admins"], stats["parties"]) == (3, 1, 2)
    assert (stats["entries"], stats["deck"], stats["watched"]) == (2, 1, 1)
    assert stats["placeholders"] == 1 and stats["members"] == 2
    assert stats["roles"] == {"leader": 2, "member": 1}
    assert sum(d["count"] for d in stats["signups_by_day"]) == 3
    assert stats["top_parties"][0]["name"] == "Movie Night"


def test_admin_tools_are_only_listed_for_admins(client):
    from app.main import mcp

    names = {t.name for t in mcp.tools(admin=False)}
    assert "admin_stats" not in names and "list_parties" in names
    assert "admin_update_settings" in {t.name for t in mcp.tools(admin=True)}
