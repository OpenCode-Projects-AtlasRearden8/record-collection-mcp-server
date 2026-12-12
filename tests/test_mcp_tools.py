from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from shoebox_records.server import create_server


def call(server: Any, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = asyncio.run(server.call_tool(name, arguments))
    assert result.is_error is False
    assert result.content
    return json.loads(result.content[0].text)


def test_tool_catalog_exposes_collection_workflow(tmp_path: Path) -> None:
    server = create_server(tmp_path / "records")
    tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}

    assert {
        "add_release",
        "search_records",
        "add_want",
        "search_want_list",
        "remove_want",
        "loan_record",
        "return_record",
        "list_loans",
        "collection_summary",
        "export_json",
    } <= set(tools)

    add_schema = tools["add_release"].input_schema
    assert {"artist", "title", "condition"} <= set(add_schema["required"])
    assert {"year", "pressing", "value", "genre", "notes"} <= set(
        add_schema["properties"]
    )

    search_schema = tools["search_records"].input_schema
    assert {"query", "genre", "artist", "condition"} <= set(search_schema["properties"])

    loan_schema = tools["loan_record"].input_schema
    assert {"release_id", "borrower"} <= set(loan_schema["required"])


def test_full_workflow_through_mcp_tools(tmp_path: Path) -> None:
    server = create_server(tmp_path / "records")

    added = call(
        server,
        "add_release",
        {
            "artist": "Sault",
            "title": "Untitled (Rise)",
            "year": 2020,
            "pressing": "Forever Living Originals",
            "condition": "NM",
            "value": 28.5,
            "genre": "Soul",
            "notes": "Two-disc gatefold.",
        },
    )
    release_id = added["release"]["id"]

    search = call(server, "search_records", {"genre": "soul", "query": "untitled"})
    assert search["total"] == 1
    assert search["releases"][0]["id"] == release_id

    want = call(
        server,
        "add_want",
        {"artist": "Sault", "title": "Untitled (Black Is)", "genre": "Soul"},
    )
    want_id = want["item"]["id"]
    assert call(server, "search_want_list", {"query": "black"})["total"] == 1
    assert call(server, "remove_want", {"want_id": want_id})["removed"]["id"] == want_id

    loan = call(
        server,
        "loan_record",
        {"release_id": release_id, "borrower": "Morgan", "due_date": "2027-03-01"},
    )
    loan_id = loan["loan"]["id"]
    active = call(server, "list_loans", {"status": "active"})
    assert active["loans"][0]["release"]["id"] == release_id

    returned = call(server, "return_record", {"loan_id": loan_id})
    assert returned["loan"]["returned_at"] is not None

    summary = call(server, "collection_summary", {})
    assert summary["records"] == 1
    assert summary["total_value"] == 28.5
    assert summary["active_loans"] == 0

    exported = call(server, "export_json", {})
    snapshot = json.loads(Path(exported["export_path"]).read_text(encoding="utf-8"))
    assert snapshot["collection"]["releases"][0]["id"] == release_id


def test_tool_errors_are_user_facing(tmp_path: Path) -> None:
    server = create_server(tmp_path / "records")

    with pytest.raises(ToolError, match="condition must be one of"):
        asyncio.run(
            server.call_tool(
                "add_release",
                {"artist": "Artist", "title": "Title", "condition": "SEALED"},
            )
        )

    with pytest.raises(ToolError, match="Provide loan_id or release_id"):
        asyncio.run(server.call_tool("return_record", {}))
