from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from . import __version__
from .storage import CONDITION_GRADES, Store, StoreError

Grade = Literal["M", "NM", "VG+", "VG", "G+", "G", "F", "P"]
LoanStatus = Literal["active", "returned", "all"]

CONDITION_HELP = f"Goldmine-style grade: {', '.join(CONDITION_GRADES)}."


@contextmanager
def _translated_errors() -> Iterator[None]:
    try:
        yield
    except StoreError as exc:
        raise ToolError(str(exc)) from exc


def create_server(data_dir: str | Path | None = None) -> MCPServer:
    store = Store(data_dir)
    server = MCPServer(
        name="shoebox-records",
        title="Shoebox Records MCP",
        version=__version__,
        instructions=(
            "Private, local-first cataloging for a vinyl collection. Records, the want list, "
            "and loans are stored as plain JSON files on this computer. Use the tools to add "
            "and search records, track loans, and export a portable JSON snapshot. Values are "
            "collector-entered tracking numbers only: do not treat them as appraisals or give "
            "appraisal advice."
        ),
    )

    @server.tool(
        name="add_release",
        description=(
            "Add one vinyl release to the collection. Warns about likely duplicates without "
            "blocking the add. Value is a user-entered tracking amount, not an appraisal."
        ),
    )
    def add_release(
        artist: Annotated[str, Field(description="Artist, band, or performer name.")],
        title: Annotated[str, Field(description="Release title.")],
        condition: Annotated[str, Field(description=CONDITION_HELP)],
        year: Annotated[
            int | None,
            Field(description="Release year between 1877 and 2100, if known."),
        ] = None,
        pressing: Annotated[
            str | None,
            Field(
                description="Pressing, reissue, label, catalog number, or color details."
            ),
        ] = None,
        value: Annotated[
            float | None,
            Field(
                description="Collector-entered value in a consistent currency. Not an appraisal."
            ),
        ] = None,
        genre: Annotated[
            str | None, Field(description="Primary genre or style.")
        ] = None,
        notes: Annotated[
            str | None,
            Field(
                description="Sleeve notes, defects, purchase context, or other details."
            ),
        ] = None,
    ) -> dict[str, Any]:
        with _translated_errors():
            return store.add_release(
                artist=artist,
                title=title,
                condition=condition,
                year=year,
                pressing=pressing,
                value=value,
                genre=genre,
                notes=notes,
            )

    @server.tool(
        name="search_records",
        description=(
            "Search the collection by free text, genre, artist, and condition. Returns matching "
            "releases with a total before pagination."
        ),
    )
    def search_records(
        query: Annotated[
            str | None,
            Field(
                description="Words to match across artist, title, pressing, genre, condition, and notes."
            ),
        ] = None,
        genre: Annotated[
            str | None, Field(description="Genre text to match, case-insensitive.")
        ] = None,
        artist: Annotated[
            str | None, Field(description="Artist text to match, case-insensitive.")
        ] = None,
        condition: Annotated[
            Grade | None,
            Field(description="Exact Goldmine-style grade to match."),
        ] = None,
        limit: Annotated[
            int, Field(description="Maximum results, 1-500.", ge=1, le=500)
        ] = 50,
        offset: Annotated[
            int, Field(description="Number of matches to skip.", ge=0)
        ] = 0,
    ) -> dict[str, Any]:
        with _translated_errors():
            return store.search_releases(
                query=query,
                genre=genre,
                artist=artist,
                condition=condition,
                limit=limit,
                offset=offset,
            )

    @server.tool(
        name="add_want",
        description="Add a release to the want list so it can be searched before buying.",
    )
    def add_want(
        artist: Annotated[str, Field(description="Artist, band, or performer name.")],
        title: Annotated[str, Field(description="Release title being sought.")],
        year: Annotated[
            int | None,
            Field(description="Desired release year between 1877 and 2100, if known."),
        ] = None,
        pressing: Annotated[
            str | None,
            Field(
                description="Desired pressing, label, catalog number, or other detail."
            ),
        ] = None,
        genre: Annotated[
            str | None, Field(description="Primary genre or style.")
        ] = None,
        notes: Annotated[
            str | None,
            Field(
                description="Want-list notes such as a maximum price or preferred seller."
            ),
        ] = None,
    ) -> dict[str, Any]:
        with _translated_errors():
            return store.add_want(
                artist=artist,
                title=title,
                year=year,
                pressing=pressing,
                genre=genre,
                notes=notes,
            )

    @server.tool(
        name="search_want_list",
        description="Search want-list entries by free text, artist, or genre.",
    )
    def search_want_list(
        query: Annotated[
            str | None,
            Field(
                description="Words to match across artist, title, pressing, genre, and notes."
            ),
        ] = None,
        artist: Annotated[
            str | None, Field(description="Artist text to match, case-insensitive.")
        ] = None,
        genre: Annotated[
            str | None, Field(description="Genre text to match, case-insensitive.")
        ] = None,
        limit: Annotated[
            int, Field(description="Maximum results, 1-500.", ge=1, le=500)
        ] = 50,
        offset: Annotated[
            int, Field(description="Number of matches to skip.", ge=0)
        ] = 0,
    ) -> dict[str, Any]:
        with _translated_errors():
            return store.search_want_list(
                query=query,
                artist=artist,
                genre=genre,
                limit=limit,
                offset=offset,
            )

    @server.tool(
        name="remove_want",
        description="Remove one item from the want list by its want-list id.",
    )
    def remove_want(
        want_id: Annotated[
            str, Field(description="Want-list id beginning with want_.")
        ],
    ) -> dict[str, Any]:
        with _translated_errors():
            return store.remove_want(want_id)

    @server.tool(
        name="loan_record",
        description=(
            "Record that a collection item is lent to someone. A release can have only one "
            "active loan at a time."
        ),
    )
    def loan_record(
        release_id: Annotated[
            str, Field(description="Collection release id beginning with rel_.")
        ],
        borrower: Annotated[
            str, Field(description="Person or place borrowing the record.")
        ],
        due_date: Annotated[
            str | None,
            Field(description="Optional return date in YYYY-MM-DD format."),
        ] = None,
        notes: Annotated[str | None, Field(description="Optional loan notes.")] = None,
    ) -> dict[str, Any]:
        with _translated_errors():
            return store.loan_record(
                release_id=release_id,
                borrower=borrower,
                due_date=due_date,
                notes=notes,
            )

    @server.tool(
        name="return_record",
        description="Mark a loan returned, using either the loan id or the release id.",
    )
    def return_record(
        loan_id: Annotated[
            str | None,
            Field(
                description="Loan id beginning with loan_. Provide this or release_id."
            ),
        ] = None,
        release_id: Annotated[
            str | None,
            Field(
                description="Release id beginning with rel_. Provide this or loan_id."
            ),
        ] = None,
    ) -> dict[str, Any]:
        with _translated_errors():
            return store.return_record(loan_id=loan_id, release_id=release_id)

    @server.tool(
        name="list_loans",
        description="List active, returned, or all loans, with release details and overdue flags.",
    )
    def list_loans(
        status: Annotated[
            LoanStatus,
            Field(description="Which loans to show: active, returned, or all."),
        ] = "active",
        borrower: Annotated[
            str | None,
            Field(description="Optional borrower text to match, case-insensitive."),
        ] = None,
    ) -> dict[str, Any]:
        with _translated_errors():
            return store.list_loans(status=status, borrower=borrower)

    @server.tool(
        name="collection_summary",
        description=(
            "Summarize counts, values, genres, conditions, want-list size, and loan status. "
            "The value total is for personal tracking, not an appraisal."
        ),
    )
    def collection_summary() -> dict[str, Any]:
        with _translated_errors():
            return store.collection_summary()

    @server.tool(
        name="export_json",
        description=(
            "Write a portable JSON snapshot containing the collection, want list, and loans. "
            "Relative paths are resolved inside the records directory; existing files are never overwritten."
        ),
    )
    def export_json(
        output_path: Annotated[
            str | None,
            Field(
                description="Optional output path. Defaults to exports/vinyl-export-<timestamp>.json."
            ),
        ] = None,
    ) -> dict[str, Any]:
        with _translated_errors():
            return store.export_json(output_path)

    return server
