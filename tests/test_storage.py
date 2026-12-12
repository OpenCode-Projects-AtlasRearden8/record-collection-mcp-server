from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from shoebox_records.storage import Store, StoreError


@pytest.fixture()
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "records")


def test_add_release_persists_complete_record(store: Store) -> None:
    result = store.add_release(
        artist="Fleetwood Mac",
        title="Rumours",
        year=1977,
        pressing="US Warner Bros. BSK 3010",
        condition="vg+",
        value=32.456,
        genre="Rock",
        notes="Small seam split on the top edge.",
    )

    release = result["release"]
    assert re.fullmatch(r"rel_[0-9a-f]{12}", release["id"])
    assert release["artist"] == "Fleetwood Mac"
    assert release["condition"] == "VG+"
    assert release["value"] == 32.46
    assert result["possible_duplicates"] == []

    document = json.loads(store.collection_path.read_text(encoding="utf-8"))
    assert document["schema_version"] == 1
    assert document["releases"] == [release]


def test_add_release_warns_about_likely_duplicate(store: Store) -> None:
    first = store.add_release(
        artist="Nina Simone",
        title="I Put a Spell on You",
        year=1965,
        pressing="Philips PHM 200-172 mono",
        condition="VG",
    )["release"]

    second = store.add_release(
        artist="nina simone",
        title="i put a spell on you",
        year=1965,
        pressing="philips phm 200-172 mono",
        condition="VG+",
    )

    assert second["possible_duplicates"] == [first["id"]]


def test_search_by_genre_text_artist_and_condition(store: Store) -> None:
    store.add_release(
        artist="John Coltrane",
        title="Blue Train",
        year=1958,
        pressing="Blue Note BLP 1577",
        condition="VG+",
        genre="Jazz",
    )
    store.add_release(
        artist="Miles Davis",
        title="Kind of Blue",
        year=1959,
        pressing="Columbia CL 1355",
        condition="VG",
        genre="Jazz",
    )
    store.add_release(
        artist="Sly and the Family Stone",
        title="Stand!",
        year=1969,
        pressing="Epic BN 26456",
        condition="G+",
        genre="Funk",
    )

    jazz = store.search_releases(genre="jazz", limit=10)
    assert jazz["total"] == 2
    assert {item["title"] for item in jazz["releases"]} == {
        "Blue Train",
        "Kind of Blue",
    }

    text = store.search_releases(query="coltrane blue", limit=10)
    assert text["total"] == 1
    assert text["releases"][0]["artist"] == "John Coltrane"

    by_artist = store.search_releases(artist="miles", limit=10)
    assert [item["title"] for item in by_artist["releases"]] == ["Kind of Blue"]

    by_grade = store.search_releases(condition="G+", limit=10)
    assert [item["title"] for item in by_grade["releases"]] == ["Stand!"]


def test_search_pagination_reports_total_before_slicing(store: Store) -> None:
    for index in range(5):
        store.add_release(
            artist="Artist",
            title=f"Album {index}",
            year=2000 + index,
            condition="NM",
            genre="Pop",
        )

    page = store.search_releases(genre="pop", limit=2, offset=3)
    assert page["total"] == 5
    assert page["limit"] == 2
    assert page["offset"] == 3
    assert [item["title"] for item in page["releases"]] == ["Album 3", "Album 4"]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"artist": " ", "title": "Title", "condition": "VG"}, "artist is required"),
        ({"artist": "Artist", "title": "", "condition": "VG"}, "title is required"),
        (
            {"artist": "Artist", "title": "Title", "condition": "SEALED"},
            "condition must be one of",
        ),
        (
            {"artist": "Artist", "title": "Title", "condition": "VG", "year": 1800},
            "year must be",
        ),
        (
            {"artist": "Artist", "title": "Title", "condition": "VG", "value": -1},
            "value cannot be negative",
        ),
    ],
)
def test_release_validation(store: Store, kwargs: dict, message: str) -> None:
    with pytest.raises(StoreError, match=message):
        store.add_release(**kwargs)


def test_want_list_add_search_and_remove(store: Store) -> None:
    added = store.add_want(
        artist="Alice Coltrane",
        title="Journey in Satchidananda",
        year=1971,
        pressing="Impulse! AS-9203",
        genre="Jazz",
        notes="Look for a clean US original.",
    )
    want_id = added["item"]["id"]
    assert re.fullmatch(r"want_[0-9a-f]{12}", want_id)

    found = store.search_want_list(query="satchidananda", genre="jazz")
    assert found["total"] == 1
    assert found["items"][0]["id"] == want_id

    removed = store.remove_want(want_id)
    assert removed["removed"]["title"] == "Journey in Satchidananda"
    assert store.search_want_list()["total"] == 0

    with pytest.raises(StoreError, match="No want-list item"):
        store.remove_want(want_id)


def test_loans_round_trip_and_duplicate_prevention(store: Store) -> None:
    release = store.add_release(
        artist="The Cure",
        title="Disintegration",
        year=1989,
        pressing="Fiction FIXH 14",
        condition="NM",
    )["release"]

    loan = store.loan_record(
        release_id=release["id"],
        borrower="Sam",
        due_date="2026-12-31",
        notes="Borrowed for a listening night.",
    )["loan"]
    assert re.fullmatch(r"loan_[0-9a-f]{12}", loan["id"])
    assert loan["returned_at"] is None

    active = store.list_loans(status="active")
    assert active["total"] == 1
    assert active["loans"][0]["release"]["title"] == "Disintegration"
    assert active["loans"][0]["overdue"] is False

    with pytest.raises(StoreError, match="already on loan"):
        store.loan_record(release_id=release["id"], borrower="Alex")

    returned = store.return_record(release_id=release["id"])["loan"]
    assert returned["returned_at"] is not None
    assert store.list_loans(status="active")["total"] == 0
    assert store.list_loans(status="returned")["total"] == 1

    with pytest.raises(StoreError, match="already been returned"):
        store.return_record(loan_id=loan["id"])

    with pytest.raises(StoreError, match="Provide loan_id or release_id"):
        store.return_record()

    with pytest.raises(StoreError, match="Provide only one"):
        store.return_record(loan_id=loan["id"], release_id=release["id"])


def test_loan_requires_existing_release_and_valid_due_date(store: Store) -> None:
    with pytest.raises(StoreError, match="No release"):
        store.loan_record(release_id="rel_000000000000", borrower="Sam")

    release = store.add_release(artist="Artist", title="Title", condition="VG")[
        "release"
    ]
    with pytest.raises(StoreError, match="YYYY-MM-DD"):
        store.loan_record(
            release_id=release["id"],
            borrower="Sam",
            due_date="next Friday",
        )


def test_summary_counts_values_genres_and_loans(store: Store) -> None:
    store.add_release(
        artist="A",
        title="One",
        condition="NM",
        genre="Soul",
        value=10,
    )
    store.add_release(
        artist="B",
        title="Two",
        condition="VG",
        genre="Soul",
        value=2.5,
    )
    store.add_want(artist="C", title="Three")
    active = store.add_release(artist="D", title="Four", condition="G")["release"]
    store.loan_record(release_id=active["id"], borrower="Jo", due_date="2020-01-01")

    summary = store.collection_summary()
    assert summary["records"] == 3
    assert summary["total_value"] == 12.5
    assert summary["genres"] == {"Soul": 2}
    assert summary["conditions"]["NM"] == 1
    assert summary["want_list_items"] == 1
    assert summary["active_loans"] == 1
    assert summary["overdue_loans"] == 1


def test_export_writes_portable_snapshot_and_refuses_overwrite(store: Store) -> None:
    release = store.add_release(
        artist="Broadcast",
        title="Tender Buttons",
        year=2005,
        condition="NM",
        genre="Electronic",
    )["release"]
    store.add_want(artist="Broadcast", title="The Noise Made by People")
    store.loan_record(release_id=release["id"], borrower="Dylan", due_date="2027-01-15")

    exported = store.export_json()
    path = Path(exported["export_path"])
    assert path.is_file()
    assert path.parent == store.data_dir / "exports"
    assert exported["counts"] == {"records": 1, "want_list_items": 1, "loans": 1}

    snapshot = json.loads(path.read_text(encoding="utf-8"))
    assert snapshot["format"] == "shoebox-records-export"
    assert snapshot["format_version"] == 1
    assert snapshot["collection"]["releases"][0]["title"] == "Tender Buttons"

    with pytest.raises(StoreError, match="overwrite"):
        store.export_json(str(path))

    relative = store.export_json("backups/copy.json")
    assert (
        Path(relative["export_path"])
        == (store.data_dir / "backups" / "copy.json").resolve()
    )


def test_export_refuses_path_outside_records_dir(store: Store) -> None:
    with pytest.raises(StoreError, match="inside the records directory"):
        store.export_json("../escape.json")


def test_corrupt_json_is_reported_clearly(store: Store) -> None:
    store.collection_path.parent.mkdir(parents=True)
    store.collection_path.write_text("{not json", encoding="utf-8")

    with pytest.raises(StoreError, match="not valid JSON"):
        store.search_releases()
