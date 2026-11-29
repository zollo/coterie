"""Sync: ready check, countdown, play."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta


def _setup(client, alice, party):
    client.post(f"/api/parties/{party}/members", json={"email": "bob@example.com"}, headers=alice)
    e = client.post(f"/api/parties/{party}/entries", json={"kind": "movie", "title": "Weapons"},
                    headers=alice).json()
    resp = client.post(f"/api/parties/{party}/sessions", json={"entry_id": e["id"]},
                       headers=alice)
    assert resp.status_code == 201, resp.text
    return e, resp.json()


def _clock(monkeypatch, start):
    from app.services import sync_service

    now = {"t": start}
    monkeypatch.setattr(sync_service, "_now", lambda: now["t"])
    return now


def test_ready_check_and_countdown(client, alice, bob, party, monkeypatch):
    now = _clock(monkeypatch, datetime.now(UTC))
    entry, s = _setup(client, alice, party)
    base = f"/api/parties/{party}/sessions/{s['id']}"
    assert s["state"] == "lobby" and len(s["participants"]) == 1

    # Opening a second sync while one is open is refused.
    again = client.post(f"/api/parties/{party}/sessions", json={"entry_id": entry["id"]},
                        headers=bob)
    assert again.status_code == 409

    client.post(f"{base}/presence", json={"ready": False}, headers=bob)
    r = client.post(f"{base}/presence", json={"ready": True}, headers=alice).json()
    assert r["state"] == "lobby"  # bob isn't ready
    r = client.post(f"{base}/presence", json={"ready": True}, headers=bob).json()
    assert r["state"] == "countdown"
    assert r["play_at"] and r["server_now"]
    assert {p["display_name"] for p in r["participants"]} == {"alice", "bob"}

    # Someone un-readies: back to the lobby.
    r = client.post(f"{base}/presence", json={"ready": False}, headers=bob).json()
    assert r["state"] == "lobby" and r["play_at"] is None
    r = client.post(f"{base}/presence", json={"ready": True}, headers=bob).json()
    assert r["state"] == "countdown"

    # Countdown over: press play.
    now["t"] += timedelta(seconds=6)
    r = client.get(f"/api/parties/{party}/sessions/current", headers=alice).json()
    assert r["state"] == "playing"

    # Done: the title moves to the rankings.
    r = client.post(f"{base}/finish", json={}, headers=bob).json()
    assert r["state"] == "finished" and r["entry"]["status"] == "watched"
    assert client.get(f"/api/parties/{party}/sessions/current", headers=alice).json() is None


def test_idle_people_dont_hold_the_countdown_up(client, alice, bob, party, monkeypatch):
    now = _clock(monkeypatch, datetime.now(UTC))
    _, s = _setup(client, alice, party)
    base = f"/api/parties/{party}/sessions/{s['id']}"
    client.post(f"{base}/presence", json={"ready": False}, headers=bob)  # bob wanders off
    now["t"] += timedelta(seconds=20)
    r = client.post(f"{base}/presence", json={"ready": True}, headers=alice).json()
    assert r["state"] == "countdown"
    assert [p["active"] for p in sorted(r["participants"], key=lambda p: p["display_name"])] == [
        True, False
    ]


def test_guests_join_the_sync(client, alice, party, monkeypatch):
    _clock(monkeypatch, datetime.now(UTC))
    _, s = _setup(client, alice, party)
    link = client.post(f"/api/parties/{party}/invites", json={"role": "guest"},
                       headers=alice).json()
    token = client.post(f"/api/invites/{link['token']}/accept",
                        json={"display_name": "Gus"}).json()["access_token"]
    guest = {"Authorization": f"Bearer {token}"}
    base = f"/api/parties/{party}/sessions/{s['id']}"
    cur = client.get(f"/api/parties/{party}/sessions/current", headers=guest).json()
    assert cur["id"] == s["id"]
    assert client.post(f"{base}/presence", json={"ready": True}, headers=guest).status_code == 200
    r = client.post(f"{base}/presence", json={"ready": True}, headers=alice).json()
    assert r["state"] == "countdown"
    # Guests can't run the session.
    assert client.post(f"{base}/cancel", headers=guest).status_code == 403
    assert client.post(f"/api/parties/{party}/sessions", json={}, headers=guest).status_code == 403


def test_reset_and_cancel(client, alice, party, monkeypatch):
    _clock(monkeypatch, datetime.now(UTC))
    _, s = _setup(client, alice, party)
    base = f"/api/parties/{party}/sessions/{s['id']}"
    assert client.post(f"{base}/presence", json={"ready": True},
                       headers=alice).json()["state"] == "countdown"
    r = client.post(f"{base}/reset", headers=alice).json()
    assert r["state"] == "lobby" and not any(p["ready"] for p in r["participants"])
    r = client.post(f"{base}/cancel", headers=alice).json()
    assert r["state"] == "cancelled" and r["entry"]["status"] == "deck"
