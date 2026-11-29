"""Importing the Notion movie tracker."""
from __future__ import annotations

import json

import httpx2

# A slice of a Notion "Export → Markdown & CSV" of the Brittany & Joe Movie Tracker.
HEADER = (
    "\ufeffTitle,Brittany’s Rating,Date,Duration,Joe’s Rating,Notes,Release Date,Season,"
    "Service,Status,Tags,Type,Watched Date,Watched On,Year\n"
)
CSV = HEADER + """The Platform,9.5,,,9,,,,Netflix,✅,,Movie,"March 10, 2024",,2019
Awake,2,,,1,,,,Netflix,✅,"Sci-Fi, Thriller, Survival",Movie,"March 13, 2024",,2021
Infinity Pool,,,,,"Didn’t finish, too boring/slow",,,Hulu,❌,,Movie,"April 29, 2024",,2023
Nobody Wants This,9,,,0,,,Season 1,Netflix,✅,,TV Series,,,
Paradise,0,,,0,,,Season 2,Hulu,,,TV Series,,,
Companion,7.5,,,8,,,,Plex,,"Sci-Fi, Thriller, Horror, AI",Movie,,,
Project Hail Mary,,,144,,★ Recommended,"August 11, 2026",,Prime,⏹️,"Sci-Fi, Space",Movie,,,2026
After We Collided,6.5,,,5,,,,Netflix,✅,"Romance, Drama",Movie,,,20??
,,,,,,,,,,,,,,
"""


def _import(client, headers, party, body=CSV, name="tracker.csv", **form):
    data = {k: (json.dumps(v) if isinstance(v, dict) else str(v).lower()) for k, v in
            form.items()}
    resp = client.post(
        f"/api/parties/{party}/import/notion",
        files={"file": (name, body.encode() if isinstance(body, str) else body, "text/csv")},
        data=data,
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_import_the_tracker(client, alice, party):
    # alice leads the party; rename her to Joe so the Joe column maps to her.
    me = client.get(f"/api/parties/{party}", headers=alice).json()["me"]
    client.patch(f"/api/parties/{party}/members/{me['id']}", json={"display_name": "Joe"},
                 headers=alice)

    dry = _import(client, alice, party, dry_run=True)
    assert dry["dry_run"] and dry["created"] == 8 and dry["skipped"] == 1
    raters = {r["column"]: r for r in dry["raters"]}
    assert raters["Joe’s Rating"]["member_id"] == me["id"]
    assert raters["Brittany’s Rating"]["member_id"] is None  # would be a new placeholder
    assert client.get(f"/api/parties/{party}/entries", headers=alice).json() == []

    summary = _import(client, alice, party)
    assert summary["created"] == 8
    assert summary["placeholders_created"] == ["Brittany"]
    assert summary["by_status"] == {"watched": 5, "abandoned": 1, "deck": 2}

    entries = {(e["title"], e["season"]): e for e in
               client.get(f"/api/parties/{party}/entries", headers=alice).json()}
    platform = entries[("The Platform", None)]
    assert platform["status"] == "watched" and platform["average"] == 9.25
    assert platform["service"] == "netflix" and platform["year"] == 2019
    assert platform["watched_on"] == "2024-03-10" and platform["my_score"] == 9
    assert entries[("Awake", None)]["tags"] == ["Sci-Fi", "Thriller", "Survival"]
    pool = entries[("Infinity Pool", None)]
    assert pool["status"] == "abandoned" and pool["notes"].startswith("Didn’t finish")
    nwt = entries[("Nobody Wants This", 1)]
    assert nwt["kind"] == "tv" and sorted(r["score"] for r in nwt["ratings"]) == [0, 9]
    # No status and only 0 placeholders: still to watch.
    paradise = entries[("Paradise", 2)]
    assert paradise["status"] == "deck" and paradise["ratings"] == []
    assert entries[("Companion", None)]["status"] == "watched"  # rated, no status
    phm = entries[("Project Hail Mary", None)]
    assert phm["status"] == "deck" and phm["runtime_minutes"] == 144
    assert phm["release_date"] == "2026-08-11" and phm["service"] == "prime"
    assert entries[("After We Collided", None)]["year"] is None

    members = client.get(f"/api/parties/{party}", headers=alice).json()["members"]
    assert {m["display_name"]: m["has_account"] for m in members} == {
        "Joe": True, "Brittany": False
    }

    # Re-importing updates in place and reuses the placeholder.
    again = _import(client, alice, party)
    assert again["created"] == 0 and again["updated"] == 8 and again["placeholders_created"] == []
    assert len(client.get(f"/api/parties/{party}/entries", headers=alice).json()) == 8


def test_rater_mapping(client, alice, party):
    ph = client.post(f"/api/parties/{party}/members", json={"display_name": "B."},
                     headers=alice).json()
    me = client.get(f"/api/parties/{party}", headers=alice).json()["me"]
    summary = _import(client, alice, party,
                      raters={"Brittany’s Rating": ph["id"], "Joe’s Rating": me["id"]})
    assert summary["placeholders_created"] == []
    e = next(e for e in client.get(f"/api/parties/{party}/entries", headers=alice).json()
             if e["title"] == "Awake")
    assert {r["member_id"]: r["score"] for r in e["ratings"]} == {ph["id"]: 2, me["id"]: 1}


def test_import_json_rows_and_notion_pages(client, alice, party):
    rows = {"rows": [{"id": "13c3a86f-0a96-4bb0-9f8c-5e5eb3f9c83c", "Title": "The Occupant",
                      "Type": "Movie", "Status": "✅", "Joe’s Rating": 8, "Year": "2020",
                      "Watched Date": "2024-03-15", "Tags": ["Thriller"]}]}
    s = _import(client, alice, party, body=json.dumps(rows), name="t.json")
    assert s["created"] == 1
    # The same page through the Notion API shape updates the same entry (by page id).
    pages = {"results": [{"object": "page", "id": "13c3a86f0a964bb09f8c5e5eb3f9c83c",
                          "properties": {
                              "Title": {"type": "title",
                                        "title": [{"plain_text": "Occupant, The"}]},
                              "Type": {"type": "select", "select": {"name": "Movie"}},
                              "Status": {"type": "select", "select": {"name": "✅"}},
                              "Joe’s Rating": {"type": "number", "number": 7},
                          }}]}
    s = _import(client, alice, party, body=json.dumps(pages), name="t.json")
    assert s["created"] == 0 and s["updated"] == 1
    e = client.get(f"/api/parties/{party}/entries", headers=alice).json()
    assert len(e) == 1 and e[0]["title"] == "Occupant, The" and e[0]["ratings"][0]["score"] == 7


def test_import_from_the_notion_api(client, alice, party, monkeypatch):
    from app.config import settings
    from app.services import notion_import

    no_token = client.post(f"/api/parties/{party}/import/notion-api",
                           json={"database_id": "36ad5d7606e347a5b6859f037a82ed27"},
                           headers=alice)
    assert no_token.status_code == 422

    monkeypatch.setattr(settings, "notion_token", "ntn_test")
    calls = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(json.loads(request.content))
        assert request.headers["authorization"] == "Bearer ntn_test"
        assert request.url.path == "/v1/databases/36ad5d7606e347a5b6859f037a82ed27/query"
        page = {"object": "page", "id": f"{len(calls):032x}", "properties": {
            "Title": {"type": "title", "title": [{"plain_text": f"Movie {len(calls)}"}]},
            "Status": {"type": "select", "select": {"name": "⏹️"}},
        }}
        more = len(calls) < 2
        return httpx2.Response(200, json={"results": [page], "has_more": more,
                                          "next_cursor": "c" if more else None})

    monkeypatch.setattr(notion_import, "transport", httpx2.MockTransport(handler))
    resp = client.post(
        f"/api/parties/{party}/import/notion-api",
        json={"database_id": "https://app.notion.com/p/36ad5d7606e347a5b6859f037a82ed27?pvs=4"},
        headers=alice,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["created"] == 2 and calls[1]["start_cursor"] == "c"


def test_only_leaders_import(client, alice, bob, party):
    client.post(f"/api/parties/{party}/members", json={"email": "bob@example.com"}, headers=alice)
    resp = client.post(f"/api/parties/{party}/import/notion",
                       files={"file": ("t.csv", CSV.encode(), "text/csv")}, headers=bob)
    assert resp.status_code == 403


def test_bad_files(client, alice, party):
    resp = client.post(f"/api/parties/{party}/import/notion",
                       files={"file": ("t.json", b"{nope", "application/json")}, headers=alice)
    assert resp.status_code == 422
    resp = client.post(f"/api/parties/{party}/import/notion",
                       files={"file": ("t.csv", b"x" * (2048 * 1024 + 10), "text/csv")},
                       headers=alice)
    assert resp.status_code == 413
