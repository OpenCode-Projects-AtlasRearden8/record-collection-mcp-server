# Status

## What was built

Shoebox Records MCP is a Python stdio MCP server for private, local-first vinyl collection management. It provides ten tools:

- `add_release`
- `search_records`
- `add_want`
- `search_want_list`
- `remove_want`
- `loan_record`
- `return_record`
- `list_loans`
- `collection_summary`
- `export_json`

Records, want-list entries, and loans are stored as readable JSON files under `SHOEBOX_RECORDS_DIR` (or a platform-specific default). Writes use temporary files plus an atomic replace. Duplicate adds produce a warning, loans support due dates and overdue flags, searches support text/genre/artist/condition filters with pagination, and exports are timestamped snapshots that refuse to overwrite existing files.

The repository includes JSON Schema Draft 2020-12 files for the collection, want list, and loan documents; a full README; an MIT license; storage tests; schema tests; MCP tool tests; and a real subprocess stdio integration test.

## How to run it

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[test]"
python -m pytest -q
```

Configure an MCP client with an entry like:

```json
{
  "mcpServers": {
    "shoebox-records": {
      "command": "/home/collector/record-collection-mcp-server/.venv/bin/python",
      "args": ["-m", "shoebox_records"],
      "env": {
        "SHOEBOX_RECORDS_DIR": "/home/collector/vinyl-records"
      }
    }
  }
}
```

See README.md for the complete usage and tool reference.

## Verification results

Performed on December 12, 2026:

- `python3 -m pytest -q`: 23 passed.
- `pytest -q`: 23 passed.
- `ruff check .`: all checks passed.
- `ruff format --check` during development: files formatted.
- `mypy shoebox_records --ignore-missing-imports`: success, no issues in 4 source files.
- `python3 -m compileall -q shoebox_records`: completed successfully.
- `python3 -m pip wheel . --no-deps --no-build-isolation`: built `shoebox_records_mcp-0.1.0-py3-none-any.whl` successfully.
- The stdio integration test launched the actual server as a subprocess through the MCP Python client and exercised add, search, want-list, loan, return, and export operations.
- Tests do not use the network.

## Known gaps

- Designed for one collector and one server process per data folder. There is no multi-user authentication or inter-process write coordination.
- stdio transport only; no HTTP or remote mode.
- No Discogs import, barcode lookup, audio fingerprinting, price lookup, or image storage.
- No automated backup rotation. Users should back up their records directory normally.
- Values are personal tracking numbers only. The project does not appraise records or provide appraisal advice.
- No app or web interface; interaction happens through an MCP client.
