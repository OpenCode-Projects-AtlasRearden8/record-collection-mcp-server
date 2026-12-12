from __future__ import annotations

import json
import math
import os
import sys
import tempfile
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

SCHEMA_VERSION = 1
CONDITION_GRADES = ("M", "NM", "VG+", "VG", "G+", "G", "F", "P")
MAX_TEXT_LENGTH = 300
MAX_NOTES_LENGTH = 4000
MAX_VALUE = 1_000_000_000

_CONDITION_ALIASES = {
    "M": "M",
    "MINT": "M",
    "NM": "NM",
    "NEAR MINT": "NM",
    "NEAR-MINT": "NM",
    "VG+": "VG+",
    "VG +": "VG+",
    "VERY GOOD PLUS": "VG+",
    "VERY GOOD+": "VG+",
    "VG": "VG",
    "VERY GOOD": "VG",
    "G+": "G+",
    "G +": "G+",
    "GOOD PLUS": "G+",
    "GOOD+": "G+",
    "G": "G",
    "GOOD": "G",
    "F": "F",
    "FAIR": "F",
    "P": "P",
    "POOR": "P",
}


class StoreError(ValueError):
    """A problem with record data or a requested operation."""


def default_data_dir() -> Path:
    override = os.environ.get("SHOEBOX_RECORDS_DIR")
    if override:
        return Path(override).expanduser()

    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path.home() / ".local" / "share"
    return base / "shoebox-records"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_string(
    value: Any,
    field: str,
    *,
    required: bool = False,
    max_length: int = MAX_TEXT_LENGTH,
) -> str | None:
    if value is None:
        if required:
            raise StoreError(f"{field} is required.")
        return None
    if not isinstance(value, str):
        raise StoreError(f"{field} must be text.")
    cleaned = value.strip()
    if required and not cleaned:
        raise StoreError(f"{field} is required.")
    if len(cleaned) > max_length:
        raise StoreError(f"{field} must be {max_length} characters or fewer.")
    return cleaned or None


def _normalize_year(year: Any) -> int | None:
    if year is None:
        return None
    if isinstance(year, bool) or not isinstance(year, int):
        raise StoreError("year must be a whole number.")
    if not 1877 <= year <= 2100:
        raise StoreError("year must be between 1877 and 2100.")
    return year


def _normalize_value(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StoreError("value must be a number.")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise StoreError("value must be a finite number.")
    if numeric < 0:
        raise StoreError("value cannot be negative.")
    if numeric > MAX_VALUE:
        raise StoreError(f"value cannot exceed {MAX_VALUE:,.0f}.")
    return round(numeric, 2)


def _normalize_condition(condition: Any) -> str:
    text = _clean_string(condition, "condition", required=True)
    assert text is not None
    key = " ".join(text.upper().split())
    grade = _CONDITION_ALIASES.get(key)
    if grade is None:
        allowed = ", ".join(CONDITION_GRADES)
        raise StoreError(f"condition must be one of: {allowed}.")
    return grade


def _normalize_due_date(due_date: Any) -> str | None:
    text = _clean_string(due_date, "due_date", max_length=40)
    if text is None:
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise StoreError("due_date must use YYYY-MM-DD format.") from exc


def _normalize_limit(value: Any, *, name: str, default: int, maximum: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise StoreError(f"{name} must be a whole number.")
    if value < 1 or value > maximum:
        raise StoreError(f"{name} must be between 1 and {maximum}.")
    return value


def _normalize_offset(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int):
        raise StoreError("offset must be a whole number.")
    if value < 0:
        raise StoreError("offset cannot be negative.")
    return value


def _matches_query(
    record: dict[str, Any], query: str | None, fields: tuple[str, ...]
) -> bool:
    if not query:
        return True
    haystack = " ".join(str(record.get(field) or "") for field in fields).casefold()
    return all(term in haystack for term in query.casefold().split())


def _matches_text(record: dict[str, Any], field: str, expected: str | None) -> bool:
    if not expected:
        return True
    return expected.casefold() in str(record.get(field) or "").casefold()


def _release_summary(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": record.get("id"),
        "artist": record.get("artist"),
        "title": record.get("title"),
        "year": record.get("year"),
        "pressing": record.get("pressing"),
        "condition": record.get("condition"),
    }


class Store:
    """JSON-file-backed storage for one collector's records."""

    def __init__(self, data_dir: str | Path | None = None) -> None:
        self.data_dir = Path(data_dir or default_data_dir()).expanduser().resolve()
        self._lock = threading.RLock()

    @property
    def collection_path(self) -> Path:
        return self.data_dir / "collection.json"

    @property
    def wantlist_path(self) -> Path:
        return self.data_dir / "wantlist.json"

    @property
    def loans_path(self) -> Path:
        return self.data_dir / "loans.json"

    def _empty_document(self, key: str) -> dict[str, Any]:
        return {"schema_version": SCHEMA_VERSION, key: []}

    def _read_document(self, path: Path, key: str) -> dict[str, Any]:
        with self._lock:
            if not path.exists():
                return self._empty_document(key)
            try:
                document = json.loads(path.read_text(encoding="utf-8"))
            except OSError as exc:
                raise StoreError(f"Could not read {path}: {exc}") from exc
            except json.JSONDecodeError as exc:
                raise StoreError(
                    f"{path} is not valid JSON. Restore a backup or fix the file before continuing."
                ) from exc
            if not isinstance(document, dict):
                raise StoreError(f"{path} must contain a JSON object.")
            if document.get("schema_version") != SCHEMA_VERSION:
                raise StoreError(
                    f"{path} has unsupported schema_version {document.get('schema_version')!r}."
                )
            if not isinstance(document.get(key), list):
                raise StoreError(f"{path} must contain a '{key}' array.")
            return document

    def _write_json(self, path: Path, document: dict[str, Any]) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=path.parent,
                prefix=f".{path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temp_name = handle.name
                json.dump(
                    document, handle, ensure_ascii=False, indent=2, sort_keys=True
                )
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, path)
        except OSError as exc:
            if "temp_name" in locals():
                Path(temp_name).unlink(missing_ok=True)
            raise StoreError(f"Could not write {path}: {exc}") from exc

    def _new_id(self, prefix: str, existing: set[str]) -> str:
        while True:
            candidate = f"{prefix}_{uuid4().hex[:12]}"
            if candidate not in existing:
                return candidate

    def add_release(
        self,
        *,
        artist: Any,
        title: Any,
        condition: Any,
        year: Any = None,
        pressing: Any = None,
        value: Any = None,
        genre: Any = None,
        notes: Any = None,
    ) -> dict[str, Any]:
        normalized = {
            "artist": _clean_string(artist, "artist", required=True),
            "title": _clean_string(title, "title", required=True),
            "year": _normalize_year(year),
            "pressing": _clean_string(pressing, "pressing"),
            "condition": _normalize_condition(condition),
            "value": _normalize_value(value),
            "genre": _clean_string(genre, "genre"),
            "notes": _clean_string(notes, "notes", max_length=MAX_NOTES_LENGTH),
        }

        with self._lock:
            document = self._read_document(self.collection_path, "releases")
            releases = document["releases"]
            existing_ids = {
                item["id"]
                for item in releases
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            }
            release = {
                "id": self._new_id("rel", existing_ids),
                **normalized,
                "added_at": _now_iso(),
            }
            duplicates = [
                item["id"]
                for item in releases
                if isinstance(item, dict)
                and str(item.get("artist") or "").casefold()
                == str(normalized["artist"]).casefold()
                and str(item.get("title") or "").casefold()
                == str(normalized["title"]).casefold()
                and item.get("year") == normalized["year"]
                and str(item.get("pressing") or "").casefold()
                == str(normalized["pressing"] or "").casefold()
            ]
            releases.append(release)
            self._write_json(self.collection_path, document)
            return {"release": release, "possible_duplicates": duplicates}

    def search_releases(
        self,
        *,
        query: str | None = None,
        genre: str | None = None,
        artist: str | None = None,
        condition: str | None = None,
        limit: int | None = 50,
        offset: int | None = 0,
    ) -> dict[str, Any]:
        query = _clean_string(query, "query")
        genre = _clean_string(genre, "genre")
        artist = _clean_string(artist, "artist")
        condition = _normalize_condition(condition) if condition else None
        limit = _normalize_limit(limit, name="limit", default=50, maximum=500)
        offset = _normalize_offset(offset)

        with self._lock:
            releases = self._read_document(self.collection_path, "releases")["releases"]
            fields = ("artist", "title", "pressing", "genre", "condition", "notes")
            matches = [
                item
                for item in releases
                if isinstance(item, dict)
                and _matches_query(item, query, fields)
                and _matches_text(item, "genre", genre)
                and _matches_text(item, "artist", artist)
                and (condition is None or item.get("condition") == condition)
            ]
            matches.sort(
                key=lambda item: (
                    str(item.get("artist") or "").casefold(),
                    str(item.get("title") or "").casefold(),
                    item.get("year") or 0,
                    str(item.get("id") or ""),
                )
            )
            return {
                "total": len(matches),
                "limit": limit,
                "offset": offset,
                "releases": matches[offset : offset + limit],
            }

    def add_want(
        self,
        *,
        artist: Any,
        title: Any,
        year: Any = None,
        pressing: Any = None,
        genre: Any = None,
        notes: Any = None,
    ) -> dict[str, Any]:
        normalized = {
            "artist": _clean_string(artist, "artist", required=True),
            "title": _clean_string(title, "title", required=True),
            "year": _normalize_year(year),
            "pressing": _clean_string(pressing, "pressing"),
            "genre": _clean_string(genre, "genre"),
            "notes": _clean_string(notes, "notes", max_length=MAX_NOTES_LENGTH),
        }
        with self._lock:
            document = self._read_document(self.wantlist_path, "items")
            items = document["items"]
            existing_ids = {
                item["id"]
                for item in items
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            }
            item = {
                "id": self._new_id("want", existing_ids),
                **normalized,
                "added_at": _now_iso(),
            }
            items.append(item)
            self._write_json(self.wantlist_path, document)
            return {"item": item}

    def search_want_list(
        self,
        *,
        query: str | None = None,
        artist: str | None = None,
        genre: str | None = None,
        limit: int | None = 50,
        offset: int | None = 0,
    ) -> dict[str, Any]:
        query = _clean_string(query, "query")
        artist = _clean_string(artist, "artist")
        genre = _clean_string(genre, "genre")
        limit = _normalize_limit(limit, name="limit", default=50, maximum=500)
        offset = _normalize_offset(offset)

        with self._lock:
            items = self._read_document(self.wantlist_path, "items")["items"]
            fields = ("artist", "title", "pressing", "genre", "notes")
            matches = [
                item
                for item in items
                if isinstance(item, dict)
                and _matches_query(item, query, fields)
                and _matches_text(item, "artist", artist)
                and _matches_text(item, "genre", genre)
            ]
            matches.sort(
                key=lambda item: (
                    str(item.get("artist") or "").casefold(),
                    str(item.get("title") or "").casefold(),
                    item.get("year") or 0,
                    str(item.get("id") or ""),
                )
            )
            return {
                "total": len(matches),
                "limit": limit,
                "offset": offset,
                "items": matches[offset : offset + limit],
            }

    def remove_want(self, want_id: Any) -> dict[str, Any]:
        want_id = _clean_string(want_id, "want_id", required=True)
        assert want_id is not None
        with self._lock:
            document = self._read_document(self.wantlist_path, "items")
            items = document["items"]
            for index, item in enumerate(items):
                if isinstance(item, dict) and item.get("id") == want_id:
                    removed = items.pop(index)
                    self._write_json(self.wantlist_path, document)
                    return {"removed": removed}
            raise StoreError(f"No want-list item with id {want_id!r}.")

    def loan_record(
        self,
        *,
        release_id: Any,
        borrower: Any,
        due_date: Any = None,
        notes: Any = None,
    ) -> dict[str, Any]:
        release_id = _clean_string(release_id, "release_id", required=True)
        borrower = _clean_string(borrower, "borrower", required=True, max_length=120)
        assert release_id is not None and borrower is not None
        due_date = _normalize_due_date(due_date)
        notes = _clean_string(notes, "notes", max_length=MAX_NOTES_LENGTH)

        with self._lock:
            collection = self._read_document(self.collection_path, "releases")
            release = next(
                (
                    item
                    for item in collection["releases"]
                    if isinstance(item, dict) and item.get("id") == release_id
                ),
                None,
            )
            if release is None:
                raise StoreError(f"No release with id {release_id!r}.")

            document = self._read_document(self.loans_path, "loans")
            active = [
                loan
                for loan in document["loans"]
                if isinstance(loan, dict)
                and loan.get("release_id") == release_id
                and loan.get("returned_at") is None
            ]
            if active:
                raise StoreError(
                    f"That record is already on loan as {active[0].get('id')} to "
                    f"{active[0].get('borrower')}."
                )

            existing_ids = {
                item["id"]
                for item in document["loans"]
                if isinstance(item, dict) and isinstance(item.get("id"), str)
            }
            loan = {
                "id": self._new_id("loan", existing_ids),
                "release_id": release_id,
                "borrower": borrower,
                "loaned_at": _now_iso(),
                "due_date": due_date,
                "returned_at": None,
                "notes": notes,
            }
            document["loans"].append(loan)
            self._write_json(self.loans_path, document)
            return {"loan": loan, "release": _release_summary(release)}

    def return_record(
        self,
        *,
        loan_id: Any = None,
        release_id: Any = None,
    ) -> dict[str, Any]:
        loan_id = _clean_string(loan_id, "loan_id")
        release_id = _clean_string(release_id, "release_id")
        if loan_id is None and release_id is None:
            raise StoreError("Provide loan_id or release_id.")
        if loan_id is not None and release_id is not None:
            raise StoreError("Provide only one of loan_id or release_id.")

        with self._lock:
            document = self._read_document(self.loans_path, "loans")
            candidates = [
                loan
                for loan in document["loans"]
                if isinstance(loan, dict)
                and (
                    (loan_id is not None and loan.get("id") == loan_id)
                    or (release_id is not None and loan.get("release_id") == release_id)
                )
            ]
            active = [loan for loan in candidates if loan.get("returned_at") is None]
            if not active:
                if candidates:
                    raise StoreError("That loan has already been returned.")
                target = loan_id or release_id
                raise StoreError(f"No active loan found for {target!r}.")
            if len(active) > 1:
                raise StoreError(
                    "Multiple active loans match that release. Return one by loan_id instead."
                )
            loan = active[0]
            loan["returned_at"] = _now_iso()
            self._write_json(self.loans_path, document)
            return {"loan": loan}

    def list_loans(
        self,
        *,
        status: str = "active",
        borrower: str | None = None,
    ) -> dict[str, Any]:
        if status not in {"active", "returned", "all"}:
            raise StoreError("status must be active, returned, or all.")
        borrower = _clean_string(borrower, "borrower")
        with self._lock:
            collection = self._read_document(self.collection_path, "releases")
            releases = {
                item.get("id"): item
                for item in collection["releases"]
                if isinstance(item, dict)
            }
            loans = self._read_document(self.loans_path, "loans")["loans"]
            selected: list[dict[str, Any]] = []
            today = date.today()
            for loan in loans:
                if not isinstance(loan, dict):
                    continue
                returned = loan.get("returned_at") is not None
                if status == "active" and returned:
                    continue
                if status == "returned" and not returned:
                    continue
                if not _matches_text(loan, "borrower", borrower):
                    continue
                enriched = dict(loan)
                release = releases.get(loan.get("release_id"))
                enriched["release"] = _release_summary(release) if release else None
                due = loan.get("due_date")
                overdue = False
                if not returned and isinstance(due, str):
                    try:
                        overdue = date.fromisoformat(due) < today
                    except ValueError:
                        overdue = False
                enriched["overdue"] = overdue
                selected.append(enriched)
            selected.sort(
                key=lambda loan: str(loan.get("loaned_at") or ""), reverse=True
            )
            return {"status": status, "total": len(selected), "loans": selected}

    def collection_summary(self) -> dict[str, Any]:
        with self._lock:
            releases = self._read_document(self.collection_path, "releases")["releases"]
            wants = self._read_document(self.wantlist_path, "items")["items"]
            loans = self._read_document(self.loans_path, "loans")["loans"]
            active_loans = [
                loan
                for loan in loans
                if isinstance(loan, dict) and loan.get("returned_at") is None
            ]
            today = date.today()
            overdue = 0
            for loan in active_loans:
                due = loan.get("due_date")
                if isinstance(due, str):
                    try:
                        if date.fromisoformat(due) < today:
                            overdue += 1
                    except ValueError:
                        pass

            genres: dict[str, int] = {}
            conditions = {grade: 0 for grade in CONDITION_GRADES}
            total_value = 0.0
            for release in releases:
                if not isinstance(release, dict):
                    continue
                genre = release.get("genre")
                if isinstance(genre, str) and genre:
                    genres[genre] = genres.get(genre, 0) + 1
                condition = release.get("condition")
                if condition in conditions:
                    conditions[condition] += 1
                value = release.get("value")
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    total_value += float(value)

            return {
                "records": sum(1 for item in releases if isinstance(item, dict)),
                "total_value": round(total_value, 2),
                "conditions": conditions,
                "genres": dict(
                    sorted(genres.items(), key=lambda item: item[0].casefold())
                ),
                "want_list_items": sum(1 for item in wants if isinstance(item, dict)),
                "active_loans": len(active_loans),
                "overdue_loans": overdue,
            }

    def export_json(self, output_path: Any = None) -> dict[str, Any]:
        output_path = _clean_string(output_path, "output_path", max_length=2000)
        with self._lock:
            collection = self._read_document(self.collection_path, "releases")
            wantlist = self._read_document(self.wantlist_path, "items")
            loans = self._read_document(self.loans_path, "loans")
            timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            if output_path is None:
                path = self.data_dir / "exports" / f"vinyl-export-{timestamp}.json"
            else:
                path = Path(output_path).expanduser()
                if not path.is_absolute():
                    path = self.data_dir / path
                path = path.resolve()
                try:
                    path.relative_to(self.data_dir)
                except ValueError as exc:
                    raise StoreError(
                        "Output path must be inside the records directory."
                    ) from exc
                if path.exists():
                    raise StoreError(f"Refusing to overwrite existing file {path}.")
            snapshot = {
                "format": "shoebox-records-export",
                "format_version": 1,
                "exported_at": _now_iso(),
                "collection": collection,
                "wantlist": wantlist,
                "loans": loans,
            }
            self._write_json(path, snapshot)
            return {
                "export_path": str(path),
                "counts": {
                    "records": len(collection["releases"]),
                    "want_list_items": len(wantlist["items"]),
                    "loans": len(loans["loans"]),
                },
                "bytes": path.stat().st_size,
            }
