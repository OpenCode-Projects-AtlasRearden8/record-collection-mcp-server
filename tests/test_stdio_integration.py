from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def payload(result: Any) -> dict[str, Any]:
    assert result.is_error is False
    return json.loads(result.content[0].text)


async def run_scenario(data_dir: Path) -> None:
    environment = os.environ.copy()
    environment["SHOEBOX_RECORDS_DIR"] = str(data_dir)
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "shoebox_records"],
        env=environment,
        cwd=str(PROJECT_ROOT),
    )

    async with (
        stdio_client(parameters) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream, read_timeout_seconds=10) as session,
    ):
        await session.initialize()
        tools = {tool.name for tool in (await session.list_tools()).tools}
        assert "add_release" in tools
        assert "export_json" in tools

        added = payload(
            await session.call_tool(
                "add_release",
                {
                    "artist": "Cocteau Twins",
                    "title": "Heaven or Las Vegas",
                    "year": 1990,
                    "pressing": "4AD CAD 0012",
                    "condition": "VG+",
                    "value": 38,
                    "genre": "Dream Pop",
                },
            )
        )
        release_id = added["release"]["id"]
        assert added["release"]["condition"] == "VG+"

        searched = payload(
            await session.call_tool(
                "search_records",
                {"genre": "dream pop", "query": "cocteau"},
            )
        )
        assert searched["total"] == 1
        assert searched["releases"][0]["id"] == release_id

        want = payload(
            await session.call_tool(
                "add_want",
                {"artist": "Cocteau Twins", "title": "Treasure", "genre": "Dream Pop"},
            )
        )
        assert want["item"]["id"].startswith("want_")

        loan = payload(
            await session.call_tool(
                "loan_record",
                {
                    "release_id": release_id,
                    "borrower": "Riley",
                    "due_date": "2027-06-01",
                },
            )
        )
        assert loan["loan"]["id"].startswith("loan_")

        loans = payload(await session.call_tool("list_loans", {"status": "active"}))
        assert loans["total"] == 1
        assert loans["loans"][0]["release"]["title"] == "Heaven or Las Vegas"

        returned = payload(
            await session.call_tool("return_record", {"release_id": release_id})
        )
        assert returned["loan"]["returned_at"] is not None

        exported = payload(await session.call_tool("export_json", {}))
        export_path = Path(exported["export_path"])
        assert export_path.is_file()
        snapshot = json.loads(export_path.read_text(encoding="utf-8"))
        assert snapshot["format"] == "shoebox-records-export"
        assert snapshot["collection"]["releases"][0]["id"] == release_id


def test_stdio_server_end_to_end(tmp_path: Path) -> None:
    asyncio.run(asyncio.wait_for(run_scenario(tmp_path / "records"), timeout=30))
