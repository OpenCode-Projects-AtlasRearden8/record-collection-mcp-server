from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from shoebox_records.storage import Store

SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schema"


def load_schema(name: str) -> dict:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


def validate(name: str, document: dict) -> None:
    Draft202012Validator(load_schema(name)).validate(document)


def test_all_schemas_are_valid_json_schema() -> None:
    for name in ("collection.schema.json", "wantlist.schema.json", "loans.schema.json"):
        Draft202012Validator.check_schema(load_schema(name))


def test_generated_documents_match_schemas(tmp_path: Path) -> None:
    store = Store(tmp_path / "records")
    release = store.add_release(
        artist="The Velvet Underground",
        title="Loaded",
        year=1970,
        pressing="Cotillion SD 9034",
        condition="VG+",
        value=45,
        genre="Rock",
        notes="Gatefold.",
    )["release"]
    store.add_want(
        artist="The Velvet Underground",
        title="White Light/White Heat",
        year=1968,
        pressing="Verve V6-5046",
        genre="Rock",
    )
    store.loan_record(
        release_id=release["id"],
        borrower="A friend",
        due_date="2027-02-01",
        notes="Handle with care.",
    )

    collection = json.loads(store.collection_path.read_text(encoding="utf-8"))
    wantlist = json.loads(store.wantlist_path.read_text(encoding="utf-8"))
    loans = json.loads(store.loans_path.read_text(encoding="utf-8"))

    validate("collection.schema.json", collection)
    validate("wantlist.schema.json", wantlist)
    validate("loans.schema.json", loans)


def test_schema_rejects_wrong_grade_and_extra_fields() -> None:
    collection = {
        "schema_version": 1,
        "releases": [
            {
                "id": "rel_0123456789ab",
                "artist": "Artist",
                "title": "Title",
                "year": 1999,
                "pressing": None,
                "condition": "SEALED",
                "value": 10,
                "genre": "Rock",
                "notes": None,
                "added_at": "2026-12-12T12:00:00+00:00",
                "secret": "not allowed",
            }
        ],
    }

    with pytest.raises(ValidationError):
        validate("collection.schema.json", collection)


def test_schema_rejects_malformed_loan() -> None:
    loans = {
        "schema_version": 1,
        "loans": [
            {
                "id": "loan_0123456789ab",
                "release_id": "rel_0123456789ab",
                "borrower": "Sam",
                "loaned_at": "2026-12-12T12:00:00+00:00",
                "returned_at": None,
                "notes": None,
            }
        ],
    }

    with pytest.raises(ValidationError):
        validate("loans.schema.json", loans)
