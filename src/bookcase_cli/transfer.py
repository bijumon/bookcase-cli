"""CSV/JSON collection export and import."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bookcase_cli.database import database
from bookcase_cli.repository import save_work

JSON_TABLES = (
    "works", "authors", "editions", "genres", "series",
    "work_authors", "work_genres", "work_series", "copies",
    "reading_log", "wishlist", "loans",
)
CSV_FIELDS = (
    "shelf_id", "title", "subtitle", "description", "first_published_year",
    "language", "cover_url", "source_url", "metadata_json", "authors_json",
    "genres_json", "editions_json", "copy_edition_json", "reading_status",
    "condition", "location", "acquired_on", "purchase_price_minor",
    "purchase_currency", "notes",
)
VALID_STATUSES = {"unread", "reading", "read", "abandoned"}
VALID_CONDITIONS = {"new", "like_new", "good", "fair", "poor", "unknown"}


def export_json(db_path: str, path: str | Path) -> Path:
    """Export normalized collection data for a full-fidelity restore."""
    payload: dict[str, Any] = {
        "format": "bookcase-cli",
        "format_version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "tables": {},
    }
    with database(db_path) as con:
        for table in JSON_TABLES:
            payload["tables"][table] = [
                dict(row) for row in con.execute(f"SELECT * FROM {table}")
            ]
    output = Path(path).expanduser()
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(payload,ensure_ascii=False,indent=2) + "\n",encoding="utf-8")
    return output


def import_json(db_path: str, path: str | Path) -> int:
    """Restore a JSON export into an empty library, preserving IDs and relationships."""
    source = Path(path).expanduser()
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except (OSError,json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read Bookcase JSON export: {exc}") from exc
    if not isinstance(payload,dict) or payload.get("format") != "bookcase-cli"             or payload.get("format_version") != 1 or not isinstance(payload.get("tables"),dict):
        raise ValueError("Unsupported or invalid Bookcase JSON export.")
    exported = payload["tables"]
    inserted = 0
    with database(db_path) as con:
        for table in JSON_TABLES:
            if con.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                raise ValueError("JSON restore requires an empty database; use CSV to merge copies.")
        for table in JSON_TABLES:
            rows = exported.get(table, [])
            if not isinstance(rows,list):
                raise ValueError(f"Invalid rows for table {table!r}.")
            if not rows:
                continue
            columns = {row["name"] for row in con.execute(f"PRAGMA table_info({table})")}
            for row in rows:
                if not isinstance(row,dict) or not row or not set(row) <= columns:
                    raise ValueError(f"Invalid row data for table {table!r}.")
                names = list(row)
                sql = (
                    f"INSERT INTO {table} ({','.join(names)}) "
                    f"VALUES ({','.join('?' for _ in names)})"
                )
                con.execute(sql,[row[name] for name in names])
                inserted += 1
    return inserted


def _json_cell(value: str | None, label: str) -> Any:
    if not value:
        return []
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid {label} JSON in CSV.") from exc


def export_csv(db_path: str, path: str | Path) -> Path:
    """Export one CSV row per physical copy; JSON fields preserve nested metadata."""
    output = Path(path).expanduser()
    output.parent.mkdir(parents=True,exist_ok=True)
    with database(db_path) as con, output.open("w",encoding="utf-8",newline="") as handle:
        writer = csv.DictWriter(handle,fieldnames=CSV_FIELDS)
        writer.writeheader()
        copies = con.execute(
            """SELECT c.*,w.shelf_id,w.title,w.subtitle,w.description,w.first_published_year,
                      w.language,w.cover_url,w.source_url,w.metadata_json,w.reading_status,
                      e.isbn10 AS _isbn10,e.isbn13 AS _isbn13,e.publisher AS _publisher,
                      e.publication_year AS _publication_year,e.language AS _edition_language,
                      e.page_count AS _page_count,e.format AS _format,e.cover_url AS _edition_cover,
                      e.metadata_json AS _edition_metadata
               FROM copies c JOIN works w ON w.id=c.work_id
               LEFT JOIN editions e ON e.id=c.edition_id ORDER BY c.id"""
        ).fetchall()
        for copy in copies:
            work_id = con.execute("SELECT work_id FROM copies WHERE id=?",(copy["id"],)).fetchone()[0]
            authors = [
                {"id":r["shelf_author_id"],"name":r["name"]}
                for r in con.execute(
                    """SELECT a.shelf_author_id,a.name FROM work_authors wa
                       JOIN authors a ON a.id=wa.author_id WHERE wa.work_id=?
                       ORDER BY wa.position""",(work_id,)
                )
            ]
            genres = [
                {"name":r["name"],"slug":r["slug"]}
                for r in con.execute(
                    """SELECT g.name,g.slug FROM work_genres wg
                       JOIN genres g ON g.id=wg.genre_id WHERE wg.work_id=?
                       ORDER BY g.name""",(work_id,)
                )
            ]
            editions = [
                {
                    "isbn10":r["isbn10"],"isbn13":r["isbn13"],"publisher":r["publisher"],
                    "publication_year":r["publication_year"],"language":r["language"],
                    "page_count":r["page_count"],"format":r["format"],"cover_url":r["cover_url"],
                    "metadata_json":_decode_json(r["metadata_json"]),
                }
                for r in con.execute("SELECT * FROM editions WHERE work_id=? ORDER BY id",(work_id,))
            ]
            current_edition = None
            if copy["edition_id"] is not None:
                current_edition = next(
                    (ed for ed in editions if ed["isbn10"] == copy["_isbn10"]
                     and ed["isbn13"] == copy["_isbn13"]
                     and ed["publisher"] == copy["_publisher"]
                     and ed["publication_year"] == copy["_publication_year"]),None
                )
                if current_edition is None:
                    current_edition = {
                        "isbn10":copy["_isbn10"],"isbn13":copy["_isbn13"],
                        "publisher":copy["_publisher"],"publication_year":copy["_publication_year"],
                        "language":copy["_edition_language"],"page_count":copy["_page_count"],
                        "format":copy["_format"],"cover_url":copy["_edition_cover"],
                        "metadata_json":_decode_json(copy["_edition_metadata"]),
                    }
                    editions.append(current_edition)
            row = {field:copy[field] if field in copy.keys() else None for field in CSV_FIELDS}
            row.update({
                "metadata_json":json.dumps(_decode_json(copy["metadata_json"]),ensure_ascii=False),
                "authors_json":json.dumps(authors,ensure_ascii=False),
                "genres_json":json.dumps(genres,ensure_ascii=False),
                "editions_json":json.dumps(editions,ensure_ascii=False),
                "copy_edition_json":json.dumps(current_edition,ensure_ascii=False),
            })
            writer.writerow(row)
    return output


def _decode_json(value: str | None) -> Any:
    if value is None:
        return None
    try:
        return json.loads(value)
    except (TypeError,json.JSONDecodeError):
        return value


def _int_or_none(value: str | None, field: str) -> int | None:
    if value in (None,""):
        return None
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"CSV field {field!r} must be an integer.") from exc


def import_csv(db_path: str, path: str | Path) -> int:
    """Import copy rows from Bookcase CSV, merging works and adding physical copies."""
    source = Path(path).expanduser()
    try:
        with source.open("r",encoding="utf-8-sig",newline="") as handle:
            reader = csv.DictReader(handle)
            if not set(CSV_FIELDS) <= set(reader.fieldnames or []):
                raise ValueError("CSV is missing required Bookcase export columns.")
            rows = list(reader)
    except OSError as exc:
        raise ValueError(f"Could not read CSV file: {exc}") from exc

    prepared = []
    for number,row in enumerate(rows,start=2):
        try:
            authors = _json_cell(row["authors_json"],"authors")
            genres = _json_cell(row["genres_json"],"genres")
            editions = _json_cell(row["editions_json"],"editions")
            chosen_edition = _json_cell(row["copy_edition_json"],"copy edition")
            if isinstance(chosen_edition,list):
                chosen_edition = chosen_edition[0] if chosen_edition else None
            matching = None
            if chosen_edition:
                matching = next((ed for ed in editions
                    if ed.get("isbn10") == chosen_edition.get("isbn10")
                    and ed.get("isbn13") == chosen_edition.get("isbn13")),None)
                if matching is None:
                    editions.append(chosen_edition)
                    matching = editions[-1]
            status = row.get("reading_status") or "unread"
            condition = row.get("condition") or "good"
            if status not in VALID_STATUSES or condition not in VALID_CONDITIONS:
                raise ValueError("Unknown reading status or copy condition.")
            record = {
                "shelf_id":_int_or_none(row.get("shelf_id"),"shelf_id"),
                "title":(row.get("title") or "").strip(),
                "subtitle":row.get("subtitle") or None,
                "description":row.get("description") or None,
                "first_published_year":_int_or_none(row.get("first_published_year"),"first_published_year"),
                "language":row.get("language") or None,
                "cover_url":row.get("cover_url") or None,
                "source_url":row.get("source_url") or None,
                "metadata_json":_decode_json(row.get("metadata_json")),
                "reading_status":status,
                "authors":authors,"genres":genres,"editions":editions,"matching_edition":matching,
            }
            if not record["title"]:
                raise ValueError("Title cannot be empty.")
            prepared.append((record,condition,row))
        except (ValueError,TypeError,AttributeError) as exc:
            raise ValueError(f"Invalid CSV row {number}: {exc}") from exc

    inserted = 0
    with database(db_path) as con:
        for record,condition,row in prepared:
            work_id,edition_id = save_work(con,record)
            con.execute(
                """INSERT INTO copies
                   (work_id,edition_id,condition,location,acquired_on,purchase_price_minor,
                    purchase_currency,notes) VALUES (?,?,?,?,?,?,?,?)""",
                (work_id,edition_id,condition,row.get("location") or None,
                 row.get("acquired_on") or None,
                 _int_or_none(row.get("purchase_price_minor"),"purchase_price_minor"),
                 row.get("purchase_currency") or None,row.get("notes") or None),
            )
            if record.get("reading_status") != "unread":
                con.execute("UPDATE works SET reading_status=? WHERE id=?",
                            (record["reading_status"],work_id))
            inserted += 1
    return inserted


def export_collection(db_path: str, path: str | Path, format_name: str = "auto") -> Path:
    selected = _format(path,format_name)
    return export_json(db_path,path) if selected == "json" else export_csv(db_path,path)


def import_collection(db_path: str, path: str | Path, format_name: str = "auto") -> int:
    selected = _format(path,format_name)
    return import_json(db_path,path) if selected == "json" else import_csv(db_path,path)


def _format(path: str | Path, requested: str) -> str:
    if requested in {"csv","json"}:
        return requested
    if requested != "auto":
        raise ValueError("Format must be auto, csv, or json.")
    suffix = Path(path).suffix.casefold()
    if suffix == ".json":
        return "json"
    if suffix == ".csv":
        return "csv"
    raise ValueError("Cannot infer format; use a .csv/.json extension or --format.")
