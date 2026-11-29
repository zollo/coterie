"""Rankings, deck, votes and Random Select."""
from __future__ import annotations

import httpx2


def _add(client, headers, party, **body):
    resp = client.post(f"/api/parties/{party}/entries", json={"kind": "movie", **body},
                       headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _bob_in(client, alice, party):
    client.post(f"/api/parties/{party}/members", json={"email": "bob@example.com"}, headers=alice)


def test_rank_a_movie(client, alice, bob, party):
    _bob_in(client, alice, party)
    e = _add(client, alice, party, title="The Platform", year=2019, status="watched",
             service="netflix", tags=["Sci-Fi", " Thriller ", "Sci-Fi"])
    assert e["tags"] == ["Sci-Fi", "Thriller"] and e["watched_on"] is not None
    url = f"/api/parties/{party}/entries/{e['id']}/ratings/me"
    assert client.put(url, json={"score": 9.5}, headers=alice).json()["my_score"] == 9.5
    resp = client.put(url, json={"score": 9}, headers=bob).json()
    assert resp["average"] == 9.25 and len(resp["ratings"]) == 2
    assert client.put(url, json={"score": 10.5}, headers=bob).status_code == 422
    assert client.put(url, json={"score": 7.25}, headers=bob).status_code == 422
    assert client.put(url, json={"score": 0}, headers=bob).json()["average"] == 4.75
    assert client.delete(url, headers=bob).json()["average"] == 9.5


def test_deck_titles_cant_be_rated_yet(client, alice, party):
    e = _add(client, alice, party, title="Past Lives")
    resp = client.put(f"/api/parties/{party}/entries/{e['id']}/ratings/me", json={"score": 5},
                      headers=alice)
    assert resp.status_code == 422


def test_tv_is_ranked_by_season_unless_allowed(client, alice, party):
    resp = client.post(f"/api/parties/{party}/entries", json={"kind": "tv", "title": "Paradise"},
                       headers=alice)
    assert resp.status_code == 422 and "season" in resp.json()["detail"]
    s1 = _add(client, alice, party, kind="tv", title="Paradise", season=1)
    s2 = _add(client, alice, party, kind="tv", title="Paradise", season=2)
    assert s1["id"] != s2["id"]
    dup = client.post(f"/api/parties/{party}/entries",
                      json={"kind": "tv", "title": "paradise", "season": 2}, headers=alice)
    assert dup.status_code == 409

    client.patch(f"/api/parties/{party}", json={"allow_series_ratings": True}, headers=alice)
    whole = _add(client, alice, party, kind="tv", title="Paradise")
    assert whole["season"] is None


def test_deck_votes(client, alice, bob, party):
    _bob_in(client, alice, party)
    e = _add(client, alice, party, title="Materialists")
    url = f"/api/parties/{party}/entries/{e['id']}/vote"
    assert client.put(url, headers=alice).json() == {"votes": 1, "voted": True}
    assert client.put(url, headers=alice).json() == {"votes": 1, "voted": True}
    assert client.put(url, headers=bob).json()["votes"] == 2
    assert client.delete(url, headers=alice).json() == {"votes": 1, "voted": False}
    deck = client.get(f"/api/parties/{party}/entries?status=deck", headers=bob).json()
    assert deck[0]["votes"] == 1 and deck[0]["voted"] is True

    # Watching it clears the votes.
    resp = client.patch(f"/api/parties/{party}/entries/{e['id']}", json={"status": "watched"},
                        headers=bob)
    assert resp.json()["votes"] == 0 and resp.json()["watched_on"]
    assert client.put(url, headers=bob).status_code == 422


def test_only_leaders_or_adders_delete(client, alice, bob, party):
    _bob_in(client, alice, party)
    a = _add(client, alice, party, title="A")
    b = _add(client, bob, party, title="B")
    assert client.delete(f"/api/parties/{party}/entries/{a['id']}", headers=bob).status_code == 403
    assert client.delete(f"/api/parties/{party}/entries/{b['id']}", headers=bob).status_code == 204
    assert client.delete(f"/api/parties/{party}/entries/{a['id']}",
                         headers=alice).status_code == 204


def test_leader_rates_for_placeholders_only(client, alice, bob, party):
    _bob_in(client, alice, party)
    ph = client.post(f"/api/parties/{party}/members", json={"display_name": "Brittany"},
                     headers=alice).json()
    bob_id = client.get(f"/api/parties/{party}", headers=bob).json()["me"]["id"]
    e = _add(client, alice, party, title="Her", status="watched")
    ok = client.put(f"/api/parties/{party}/entries/{e['id']}/ratings/{ph['id']}",
                    json={"score": 7}, headers=alice)
    assert ok.status_code == 200 and ok.json()["average"] == 7
    no = client.put(f"/api/parties/{party}/entries/{e['id']}/ratings/{bob_id}",
                    json={"score": 1}, headers=alice)
    assert no.status_code == 403


def test_random_from_the_deck(client, alice, party, monkeypatch):
    from app.services import entry_service

    empty = client.post(f"/api/parties/{party}/random", json={"mode": "deck"}, headers=alice)
    assert empty.status_code == 404
    a = _add(client, alice, party, title="A")
    _add(client, alice, party, title="B", kind="tv", season=1)
    _add(client, alice, party, title="C", status="watched")
    client.put(f"/api/parties/{party}/entries/{a['id']}/vote", headers=alice)

    seen = {}

    def choices(pop, weights, k):
        seen["pool"] = [(e.title, w) for e, w in zip(pop, weights, strict=True)]
        return [pop[0]]

    monkeypatch.setattr(entry_service.rng, "choices", choices)
    resp = client.post(f"/api/parties/{party}/random", json={"mode": "deck"}, headers=alice)
    assert resp.status_code == 200
    assert sorted(seen["pool"]) == [("A", 2), ("B", 1)]
    assert resp.json()["pool_size"] == 2 and resp.json()["entry"]["title"] in {"A", "B"}

    movies = client.post(f"/api/parties/{party}/random", json={"mode": "deck", "kind": "movie"},
                         headers=alice).json()
    assert movies["pool_size"] == 1 and movies["entry"]["title"] == "A"


def test_discover_needs_a_catalog(client, alice, party):
    resp = client.post(f"/api/parties/{party}/random", json={"mode": "discover"}, headers=alice)
    assert resp.status_code == 422 and "Plex" in resp.json()["detail"]


PLEX = {
    "/": {"MediaContainer": {"friendlyName": "Zollo Plex"}},
    "/library/sections": {"MediaContainer": {"Directory": [
        {"key": "1", "type": "movie", "title": "Movies"},
        {"key": "2", "type": "show", "title": "TV Shows"},
        {"key": "3", "type": "artist", "title": "Music"},
    ]}},
    "/library/sections/1/all": {"MediaContainer": {"Metadata": [
        {"ratingKey": 11, "type": "movie", "title": "Prisoners", "year": 2013,
         "duration": 9180000},
        {"ratingKey": 12, "type": "movie", "title": "Sicario", "year": 2015},
    ]}},
    "/library/sections/2/all": {"MediaContainer": {"Metadata": [
        {"ratingKey": 21, "type": "show", "title": "Severance", "year": 2022},
    ]}},
}


def _plex(monkeypatch, party_id=None):
    from app.services import plex_service

    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.headers.get("X-Plex-Token") != "tok":
            return httpx2.Response(401)
        return httpx2.Response(200, json=PLEX[request.url.path])

    monkeypatch.setattr(plex_service, "transport", httpx2.MockTransport(handler))
    plex_service._cache.clear()
    return seen


def test_plex_integration(client, alice, party, monkeypatch):
    seen = _plex(monkeypatch)
    client.patch(f"/api/parties/{party}", json={"plex_url": "http://plex.lan:32400",
                                                "plex_token": "tok"}, headers=alice)
    status = client.post(f"/api/parties/{party}/plex/test", headers=alice).json()
    assert status == {"ok": True, "server_name": "Zollo Plex",
                      "libraries": ["Movies (movie)", "TV Shows (show)"], "error": None}
    assert str(seen[0].url).startswith("http://plex.lan:32400/")

    found = client.get(f"/api/parties/{party}/search?q=pris", headers=alice).json()
    assert found["sources"] == ["plex"]
    assert found["results"][0]["title"] == "Prisoners"
    assert found["results"][0]["runtime_minutes"] == 153

    # "Something new" skips what the party already has.
    _add(client, alice, party, title="Prisoners", status="watched")
    _add(client, alice, party, title="Severance", kind="tv", season=1)
    pick = client.post(f"/api/parties/{party}/random", json={"mode": "discover"},
                       headers=alice).json()
    assert pick["pool_size"] == 1 and pick["candidate"]["title"] == "Sicario"
    assert pick["candidate"]["service"] == "plex"

    deck = client.post(f"/api/parties/{party}/entries/from-candidate", json=pick["candidate"],
                       headers=alice)
    assert deck.status_code == 201 and deck.json()["status"] == "deck"
    none = client.post(f"/api/parties/{party}/random", json={"mode": "discover"}, headers=alice)
    assert none.status_code == 404

    client.patch(f"/api/parties/{party}", json={"plex_token": "wrong"}, headers=alice)
    bad = client.post(f"/api/parties/{party}/plex/test", headers=alice).json()
    assert bad["ok"] is False and "token" in bad["error"]


def test_tmdb_discover_uses_party_services(client, alice, party, monkeypatch):
    from app.config import settings
    from app.services import tmdb_service

    monkeypatch.setattr(settings, "tmdb_api_key", "k")
    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={"results": [
            {"id": 1, "title": "Weapons", "release_date": "2025-08-08", "poster_path": "/w.jpg"}
        ]})

    monkeypatch.setattr(tmdb_service, "transport", httpx2.MockTransport(handler))
    pick = client.post(f"/api/parties/{party}/random",
                       json={"mode": "discover", "kind": "movie"}, headers=alice).json()
    assert pick["candidate"]["title"] == "Weapons"
    assert pick["candidate"]["poster_url"] == "https://image.tmdb.org/t/p/w500/w.jpg"
    params = seen[0].url.params
    assert params["with_watch_providers"] == "8"  # Netflix; Plex has no TMDB provider
    assert params["api_key"] == "k"

    _add(client, alice, party, title="Her", year=2013, status="watched")
    filled = client.post(f"/api/parties/{party}/entries/posters", headers=alice).json()
    assert filled["filled"] == 1
