"""MCP server: auth, tools generated from the OpenAPI schema, and real calls."""
from __future__ import annotations

import base64
import json

from app.main import app, mcp
from app.mcp_server import EXCLUDED, build_operations, tools_document

MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


def _key(client, headers) -> str:
    return client.post("/api/api-keys", json={"name": "test"}, headers=headers).json()["key"]


def _mcp_headers(client, headers) -> dict[str, str]:
    return {**MCP_HEADERS, "Authorization": f"Bearer {_key(client, headers)}"}


def _rpc(client, headers, method, params=None, url="/mcp"):
    body = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    resp = client.post(url, headers=headers, content=json.dumps(body))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _initialize(client, headers, url="/mcp"):
    return _rpc(
        client,
        headers,
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "pytest", "version": "1"},
        },
        url=url,
    )


def _tools(client, headers) -> dict[str, dict]:
    return {t["name"]: t for t in _rpc(client, headers, "tools/list", {})["result"]["tools"]}


def _call(client, headers, name, arguments=None):
    return _rpc(client, headers, "tools/call", {"name": name, "arguments": arguments or {}})[
        "result"
    ]


# ---------------------------------------------------------------- drift checks


def test_every_operation_is_a_tool_or_excluded_with_a_reason():
    """New routes become tools automatically; exclusions must name real operations."""
    spec = app.openapi()
    operation_ids = {
        op["operationId"] for item in spec["paths"].values() for op in item.values()
    }
    assert set(EXCLUDED) <= operation_ids, f"stale EXCLUDED: {set(EXCLUDED) - operation_ids}"
    assert all(reason.strip() for reason in EXCLUDED.values())
    tools = {t.name for t in mcp.tools()}
    assert tools == operation_ids - set(EXCLUDED)


def test_tools_carry_the_api_contract():
    tools = {t.name: t for t in mcp.tools()}
    add = tools["add_entry"]
    # The request body's fields are the tool's arguments, with the API's own schema.
    assert set(add.input_schema["required"]) == {"party_id", "kind", "title"}
    assert add.input_schema["properties"]["kind"]["$ref"] == "#/$defs/EntryKind"
    assert "EntryKind" in add.input_schema["$defs"]
    assert tools["list_entries"].annotations.read_only_hint is True
    assert tools["delete_party"].annotations.destructive_hint is True
    assert tools["import_notion_file"].input_schema["properties"]["file"]["contentEncoding"] == (
        "base64"
    )
    # Descriptions come from the route docstrings.
    assert "0 (didn't watch" in tools["rate_entry"].description


def test_published_tool_list_is_current():
    """docs/mcp-tools.json must match what the server serves (CI regenerates it too)."""
    from pathlib import Path

    published = Path(__file__).resolve().parents[2] / "docs" / "mcp-tools.json"
    expected = json.loads(json.dumps(tools_document(mcp)))
    assert json.loads(published.read_text()) == expected, (
        "docs/mcp-tools.json is stale: run `make openapi`"
    )


def test_build_operations_rejects_operations_without_ids():
    import pytest

    spec = {"paths": {"/api/x": {"get": {"responses": {}}}}}
    with pytest.raises(ValueError, match="operation_id"):
        build_operations(spec)


# ---------------------------------------------------------------- endpoint


def test_mcp_requires_a_key(client, alice):
    assert client.post("/mcp", headers=MCP_HEADERS, content="{}").status_code == 401
    bad = {**MCP_HEADERS, "Authorization": "Bearer coterie_nope"}
    resp = client.post("/mcp", headers=bad, content="{}")
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"


def test_tools_list(client, alice):
    headers = _mcp_headers(client, alice)
    init = _initialize(client, headers)
    assert init["result"]["serverInfo"]["name"] == "coterie"
    assert "list_parties" in init["result"]["instructions"]
    names = set(_tools(client, headers))
    assert {"list_parties", "list_entries", "add_entry", "rate_entry", "random_pick"} <= names
    assert "login" not in names and "create_api_key" not in names
    assert "accept_invite" not in names


def test_rank_a_movie_through_mcp(client, alice, party):
    headers = _mcp_headers(client, alice)
    _initialize(client, headers)

    parties = _call(client, headers, "list_parties")["structuredContent"]["result"]
    assert parties[0]["id"] == party

    added = _call(
        client,
        headers,
        "add_entry",
        {"party_id": party, "kind": "movie", "title": "Prisoners", "year": 2013,
         "status": "watched"},
    )
    assert not added.get("isError"), added
    entry_id = added["structuredContent"]["id"]
    rated = _call(
        client, headers, "rate_entry", {"party_id": party, "entry_id": entry_id, "score": 8.5}
    )
    assert rated["structuredContent"]["my_score"] == 8.5
    # The REST API sees the same thing.
    rows = client.get(f"/api/parties/{party}/entries", headers=alice).json()
    assert rows[0]["average"] == 8.5

    # API validation errors come back as readable tool errors.
    bad = _call(
        client, headers, "rate_entry", {"party_id": party, "entry_id": entry_id, "score": 11}
    )
    assert bad["isError"] is True and "score" in bad["content"][0]["text"]
    unknown = _call(client, headers, "add_entry", {"party_id": party, "kind": "movie",
                                                     "title": "X", "colour": "red"})
    assert unknown["isError"] is True and "colour" in unknown["content"][0]["text"]

    done = _call(client, headers, "delete_entry", {"party_id": party, "entry_id": entry_id})
    assert done["content"][0]["text"] == "Done."


def test_import_a_file_as_base64(client, alice, party):
    headers = _mcp_headers(client, alice)
    csv_text = "Title,Type,Status,Alice’s Rating\nHer,Movie,✅,7\n"
    result = _call(
        client,
        headers,
        "import_notion_file",
        {"party_id": party, "file": base64.b64encode(csv_text.encode()).decode()},
    )
    assert not result.get("isError"), result
    assert result["structuredContent"]["created"] == 1


def test_key_in_the_url(client, alice):
    """For clients that only take a URL (claude.ai connectors)."""
    key = _key(client, alice)
    url = f"/mcp?key={key}"
    _initialize(client, MCP_HEADERS, url=url)
    resp = client.post(
        url,
        headers=MCP_HEADERS,
        content=json.dumps(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "whoami", "arguments": {}}}
        ),
    )
    assert resp.json()["result"]["structuredContent"]["email"] == "alice@example.com"


def test_session_tokens_cannot_be_used_to_reach_key_management(client, alice):
    """Even a password session can't create keys over MCP: those routes aren't tools."""
    headers = {**MCP_HEADERS, **alice}
    result = _call(client, headers, "create_api_key", {"name": "x"})
    assert result["isError"] is True and "Unknown tool" in result["content"][0]["text"]
