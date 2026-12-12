# Shoebox Records MCP

A private, local-first [Model Context Protocol](https://modelcontextprotocol.io) server for people whose vinyl records live in shoeboxes, milk crates, and half-finished spreadsheets. It gives an AI client a small, dependable set of tools for cataloging records, searching by genre, keeping a want list, tracking loans, and exporting a portable JSON snapshot.

Everything stays on your computer. The server uses plain JSON files, makes no network requests, needs no account, and has no API keys.

Built and maintained by **Asdale Dynamics, LLC**.

## Why it exists

Record collectors routinely face a simple, expensive question at a flea market or record store: "Do I already own this pressing?" A spreadsheet can answer it if it is complete. A shoebox cannot. Discogs can answer it if you have a connection, an account, and a listing that matches your private copy. Shoebox Records MCP is for the in-between case: a private, structured catalog that an AI assistant can query locally.

It records the details that matter when you are standing in a store:

- Artist and title
- Release year
- Pressing, label, catalog number, or color
- Goldmine-style condition
- A value you enter for your own tracking
- Genre and free-form notes
- Want-list entries
- Who borrowed a record and when it is due back

Values are personal tracking numbers only. This project does **not** appraise records and does not provide appraisal advice.

## Requirements

- Python 3.10 or newer
- An MCP client, such as Claude Desktop or another client that supports local stdio servers
- No network connection is needed after the Python dependencies are installed
- No account, API key, or online service is needed

## Install

Run these commands from the project folder.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[test]"
```

On Windows PowerShell:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
```

The package installs a `shoebox-records` console command and a `python -m shoebox_records` module. Both start the same stdio MCP server.

## Usage

### 1. Run the test suite

```bash
source .venv/bin/activate
python -m pytest -q
```

The tests create temporary data folders, exercise the storage layer, validate every generated document against the JSON Schema files, and launch the real stdio server through the MCP Python client. They do not use the network.

### 2. Configure your MCP client

Add this entry to your client's MCP configuration. Change the two absolute paths so they point at the virtual environment Python and a folder where you want the collection stored.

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

On Windows, the command is typically:

```json
"command": "C:\\Users\\collector\\record-collection-mcp-server\\.venv\\Scripts\\python.exe"
```

If you installed the package globally, you can use the console script instead:

```json
{
  "mcpServers": {
    "shoebox-records": {
      "command": "shoebox-records",
      "env": {
        "SHOEBOX_RECORDS_DIR": "/home/collector/vinyl-records"
      }
    }
  }
}
```

Restart the MCP client after changing its configuration.

If you are new to MCP, the flow is: install this package, pick or create a folder for your JSON record files, add the configuration above to your MCP client, restart the client, then ask it to add or find records. The server itself waits on standard input/output and does not print a welcome message.

### 3. Use it in plain language

Once connected, ask your AI client things like:

- "Add my 1977 US pressing of Fleetwood Mac's Rumours. The condition is VG+, pressing is Warner Bros. BSK 3010, value is 32, genre Rock, and there is a small seam split."
- "Show me every jazz record in my collection."
- "Do I own anything by Alice Coltrane?"
- "Add Journey in Satchidananda to my want list. Impulse! AS-9203, jazz."
- "What is on my want list?"
- "Loan Disintegration to Sam, due 2026-12-31."
- "Show my active loans and tell me which are overdue."
- "Export my collection as JSON."

The AI client decides when to call the tools, but the data always lands in ordinary local files.

### 4. Start the server directly, if needed

```bash
source .venv/bin/activate
python -m shoebox_records
```

This command waits for MCP messages on stdin and writes MCP messages to stdout. It is not an interactive shell. Use your MCP client to talk to it.

## Tool reference

| Tool | What it does | Important arguments |
| --- | --- | --- |
| `add_release` | Adds one record and warns about likely duplicates without blocking the add | `artist`, `title`, `condition`, `year`, `pressing`, `value`, `genre`, `notes` |
| `search_records` | Searches the collection by text, genre, artist, or exact grade | `query`, `genre`, `artist`, `condition`, `limit`, `offset` |
| `add_want` | Adds a release to the want list | `artist`, `title`, `year`, `pressing`, `genre`, `notes` |
| `search_want_list` | Searches want-list entries | `query`, `artist`, `genre`, `limit`, `offset` |
| `remove_want` | Removes one want-list entry | `want_id` |
| `loan_record` | Records an outgoing loan; one active loan per release | `release_id`, `borrower`, `due_date`, `notes` |
| `return_record` | Marks a loan returned by loan id or release id | `loan_id` or `release_id` |
| `list_loans` | Lists active, returned, or all loans with overdue flags | `status`, `borrower` |
| `collection_summary` | Reports counts, value total, genres, conditions, wants, and loans | none |
| `export_json` | Writes a portable snapshot of the collection, want list, and loans | `output_path` |

### Conditions

Use one of these grades:

`M`, `NM`, `VG+`, `VG`, `G+`, `G`, `F`, `P`

Common spellings such as `Near Mint` or `Very Good Plus` are normalized to `NM` and `VG+`.

### Search behavior

- Text searches are case-insensitive.
- Every word in a query must appear somewhere in the searchable fields.
- Genre and artist filters use case-insensitive substring matching.
- Condition filtering is exact after normalization.
- Results are sorted by artist, title, year, and id.
- `total` is reported before `limit` and `offset` are applied.
- Search limits are 1 to 500.

### Duplicate warnings

`add_release` compares artist, title, year, and pressing against records already in the collection. If they all match, the response includes the ids of the possible duplicates. The add still succeeds because collectors sometimes own multiple copies, variants, or damaged replacements.

### Loans

A release can have only one active loan at a time. Start a loan with `loan_record`. End it with `return_record` using either the loan id or the release id. `list_loans` adds a release summary, a computed `overdue` flag, and sorts newer loans first. Due dates use `YYYY-MM-DD`.

### Export

`export_json` writes one snapshot containing:

- `collection.json`
- `wantlist.json`
- `loans.json`
- An export timestamp and format version

With no path, the file goes to `exports/vinyl-export-<UTC timestamp>.json` inside the records directory. Relative paths are resolved inside the records directory. All export paths must stay inside that directory, and existing files are never overwritten. The tool refuses to overwrite so a mistaken export cannot erase an earlier backup.

## Values are not appraisals

This server stores only numbers you enter. It never looks up record prices, never estimates market value, and never offers buying or selling advice. Use it to track what you paid or what you want to pay, not to decide what a record is worth.

## Data directory

The server uses `SHOEBOX_RECORDS_DIR` when it is set. Otherwise it uses:

| Platform | Default |
| --- | --- |
| Linux | `~/.local/share/shoebox-records` |
| macOS | `~/Library/Application Support/shoebox-records` |
| Windows | `%LOCALAPPDATA%\shoebox-records` |

The folder contains plain, human-readable JSON:

```text
vinyl-records/
├── collection.json
├── wantlist.json
├── loans.json
└── exports/
    └── vinyl-export-20261212T120000000000Z.json
```

Writes use a temporary file and an atomic replace in the same directory. A crash during a write should leave the previous file intact. Corruption is reported clearly instead of being silently discarded.

The files are plain text. Back them up with any normal file backup tool. There is no cloud sync, database server, or hidden format.

## Schema

The `schema/` folder contains JSON Schema Draft 2020-12 files:

- `schema/collection.schema.json`
- `schema/wantlist.schema.json`
- `schema/loans.schema.json`

They define required fields, id patterns, valid grades, year bounds, loan dates, and allowed additional properties. The test suite validates schema documents themselves and validates generated files against these schemas. The schema files are documentation and a test aid; the runtime does not depend on a network or a remote schema host.

## Privacy and security

- No network calls, telemetry, analytics, accounts, or API keys.
- No personal data is bundled with the project.
- Data is stored only in the configured local folder.
- Export files are written only inside that folder.
- The server is stdio-only. It does not open an HTTP port.
- Values are collector-entered numbers and are not appraisals.
- The project does not give appraisal, insurance, tax, or medical advice.

If you share a machine, use normal operating-system file permissions to protect your records folder. The JSON files are readable by anyone who can read that folder.

## Development

Project layout:

```text
shoebox_records/
├── __init__.py
├── __main__.py
├── py.typed
├── server.py
└── storage.py
schema/
├── collection.schema.json
├── loans.schema.json
└── wantlist.schema.json
tests/
├── test_mcp_tools.py
├── test_schema.py
├── test_stdio_integration.py
└── test_storage.py
```

Useful checks:

```bash
source .venv/bin/activate
python -m pytest -q
python -m compileall -q shoebox_records
```

The test suite covers:

- Full release creation and persistence
- Duplicate warnings
- Text, genre, artist, condition, and pagination searches
- Input validation
- Want-list add, search, and removal
- Loan creation, duplicate prevention, return, and overdue reporting
- Summary counts and value totals
- JSON export and overwrite protection
- Corrupt-file handling
- Schema validation
- MCP tool discovery and full tool workflows
- A real stdio subprocess integration test through the MCP client

No tests require network access.

## Known limits

- Single-collector design. There is no multi-user authentication.
- Local stdio transport only. There is no remote HTTP server.
- No audio fingerprinting, barcode lookup, or automatic metadata lookup.
- No image storage.
- Values are not appraisals and are never fetched from a price service.
- Concurrent writes from multiple server processes are not coordinated. Run one server per data folder.

## License

MIT License. See [LICENSE](LICENSE).

Copyright (c) 2026 Asdale Dynamics, LLC.

Built by [Asdale Dynamics, LLC](https://dylanasdale.github.io) for clear, local-first, beginner-friendly tools. The company focus is practical AI education, books, and open-source utilities that work without accounts or cloud dependencies.
