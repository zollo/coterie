"""Parties, members, magic links and permissions."""
from __future__ import annotations

from .conftest import register


def _guest(client, alice, party, name="Gus", **invite):
    link = client.post(
        f"/api/parties/{party}/invites", json={"role": "guest", **invite}, headers=alice
    ).json()
    resp = client.post(f"/api/invites/{link['token']}/accept", json={"display_name": name})
    assert resp.status_code == 200, resp.text
    return link, {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_create_and_configure_a_party(client, alice):
    resp = client.post(
        "/api/parties",
        json={"name": "  Date Night ", "services": ["Netflix", "plex", "netflix"],
              "plex_url": "http://plex.lan:32400/", "plex_token": "secret-token"},
        headers=alice,
    )
    assert resp.status_code == 201, resp.text
    party = resp.json()
    assert party["name"] == "Date Night"
    assert party["services"] == ["netflix", "plex"]
    assert party["plex_url"] == "http://plex.lan:32400"
    assert party["plex_configured"] is True
    assert "secret-token" not in resp.text
    assert party["me"]["role"] == "leader" and party["members"][0]["has_account"]

    pid = party["id"]
    resp = client.patch(f"/api/parties/{pid}", json={"countdown_seconds": 10,
                                                      "allow_series_ratings": True}, headers=alice)
    assert resp.json()["countdown_seconds"] == 10 and resp.json()["allow_series_ratings"]
    resp = client.patch(f"/api/parties/{pid}", json={"plex_url": None}, headers=alice)
    assert resp.json()["plex_configured"] is False

    bad = client.post("/api/parties", json={"name": "x", "services": ["betamax"]}, headers=alice)
    assert bad.status_code == 422

    listed = client.get("/api/parties", headers=alice).json()
    assert listed[0]["my_role"] == "leader" and listed[0]["member_count"] == 1


def test_strangers_cant_see_a_party(client, alice, bob, party):
    assert client.get(f"/api/parties/{party}", headers=bob).status_code == 404
    assert client.get(f"/api/parties/{party}/entries", headers=bob).status_code == 404
    assert client.get(f"/api/parties/{party}").status_code == 401


def test_leader_adds_members_and_placeholders(client, alice, bob, party):
    resp = client.post(f"/api/parties/{party}/members", json={"email": "BOB@example.com"},
                       headers=alice)
    assert resp.status_code == 201, resp.text
    assert resp.json()["email"] == "bob@example.com"
    assert client.get(f"/api/parties/{party}", headers=bob).json()["me"]["role"] == "member"
    # Members can't manage the party.
    assert client.patch(f"/api/parties/{party}", json={"name": "x"}, headers=bob).status_code == 403
    assert client.post(f"/api/parties/{party}/members", json={"display_name": "X"},
                       headers=bob).status_code == 403
    dup = client.post(f"/api/parties/{party}/members", json={"email": "bob@example.com"},
                      headers=alice)
    assert dup.status_code == 409
    nobody = client.post(f"/api/parties/{party}/members", json={"email": "who@example.com"},
                         headers=alice)
    assert nobody.status_code == 404

    ph = client.post(f"/api/parties/{party}/members", json={"display_name": "Brittany"},
                     headers=alice).json()
    assert ph["has_account"] is False

    # Brittany signs up later and claims the placeholder.
    register(client, "brittany@example.com", name="Britt")
    resp = client.patch(f"/api/parties/{party}/members/{ph['id']}",
                        json={"claim_email": "brittany@example.com"}, headers=alice)
    assert resp.status_code == 200 and resp.json()["has_account"] is True


def test_last_leader_cant_leave(client, alice, bob, party):
    me = client.get(f"/api/parties/{party}", headers=alice).json()["me"]
    resp = client.delete(f"/api/parties/{party}/members/{me['id']}", headers=alice)
    assert resp.status_code == 422
    bob_m = client.post(f"/api/parties/{party}/members", json={"email": "bob@example.com"},
                        headers=alice).json()
    client.patch(f"/api/parties/{party}/members/{bob_m['id']}", json={"role": "leader"},
                 headers=alice)
    left = client.delete(f"/api/parties/{party}/members/{me['id']}", headers=alice)
    assert left.status_code == 204
    assert client.get(f"/api/parties/{party}", headers=alice).status_code == 404


def test_guest_magic_link(client, alice, party):
    entry = client.post(f"/api/parties/{party}/entries",
                        json={"kind": "movie", "title": "Her", "status": "watched"},
                        headers=alice).json()
    client.post(f"/api/parties/{party}/entries", json={"kind": "movie", "title": "Queued"},
                headers=alice)
    link, guest = _guest(client, alice, party, max_uses=1)
    assert link["url"].endswith(f"/join/{link['token']}")

    preview = client.get(f"/api/invites/{link['token']}").json()
    assert preview["party_name"] == "Movie Night" and preview["valid"] is False  # used up

    # Guests see rankings only...
    rows = client.get(f"/api/parties/{party}/entries", headers=guest).json()
    assert [r["title"] for r in rows] == ["Her"]
    assert client.get(f"/api/parties/{party}", headers=guest).json()["me"]["role"] == "guest"
    assert [p["id"] for p in client.get("/api/parties", headers=guest).json()] == [party]
    # ...and can't rate, add, vote or roll.
    assert client.put(f"/api/parties/{party}/entries/{entry['id']}/ratings/me",
                      json={"score": 5}, headers=guest).status_code == 403
    assert client.post(f"/api/parties/{party}/entries", json={"kind": "movie", "title": "X"},
                       headers=guest).status_code == 403
    assert client.post(f"/api/parties/{party}/random", json={}, headers=guest).status_code == 403
    # A guest token is no account.
    assert client.get("/api/auth/me", headers=guest).status_code == 401
    assert client.post("/api/parties", json={"name": "Mine"}, headers=guest).status_code == 403

    again = client.post(f"/api/invites/{link['token']}/accept", json={"display_name": "Eve"})
    assert again.status_code == 403


def test_guest_access_ends_when_the_link_expires(client, alice, party, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from app.services import party_service

    _, guest = _guest(client, alice, party, expires_in_hours=1)
    later = datetime.now(UTC) + timedelta(hours=2)
    monkeypatch.setattr(party_service, "_now", lambda: later)
    assert client.get(f"/api/parties/{party}", headers=guest).status_code == 401


def test_guest_tokens_are_bound_to_their_party(client, alice, party):
    other = client.post("/api/parties", json={"name": "Other"}, headers=alice).json()["id"]
    _, guest = _guest(client, alice, party)
    assert client.get(f"/api/parties/{other}", headers=guest).status_code == 404


def test_member_magic_link(client, alice, bob, party):
    link = client.post(f"/api/parties/{party}/invites", json={"role": "member"},
                       headers=alice).json()
    anon = client.post(f"/api/invites/{link['token']}/accept", json={})
    assert anon.status_code == 403
    resp = client.post(f"/api/invites/{link['token']}/accept", json={}, headers=bob)
    assert resp.status_code == 200 and resp.json()["party_id"] == party
    assert client.get(f"/api/parties/{party}", headers=bob).json()["me"]["role"] == "member"

    # Revoked links stop working.
    client.delete(f"/api/parties/{party}/invites/{link['id']}", headers=alice)
    carol = register(client, "carol@example.com")
    assert client.post(f"/api/invites/{link['token']}/accept", json={},
                       headers=carol).status_code == 403
    assert client.get("/api/invites/cti_nope").status_code == 404


def test_delete_party(client, alice, party):
    assert client.delete(f"/api/parties/{party}", headers=alice).status_code == 204
    assert client.get("/api/parties", headers=alice).json() == []
