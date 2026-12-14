"""Collection and wishlist persistence operations."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from bookcase_cli.database import database


def _json(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def save_work(connection: sqlite3.Connection, record: dict[str, Any]) -> tuple[int, int | None]:
    """Insert or update a work and its authors/editions; return local IDs."""
    shelf_id = record.get("shelf_id")
    row = None
    if shelf_id is not None:
        row = connection.execute("SELECT id FROM works WHERE shelf_id = ?", (shelf_id,)).fetchone()
    if row:
        work_id = int(row["id"])
        connection.execute(
            """UPDATE works SET title=?, subtitle=?, description=?, first_published_year=?,
               language=?, cover_url=?, source_url=?, metadata_json=?, updated_at=CURRENT_TIMESTAMP
               WHERE id=?""",
            (
                record["title"], record.get("subtitle"), record.get("description"),
                record.get("first_published_year"), record.get("language"),
                record.get("cover_url"), record.get("source_url"), _json(record.get("metadata_json")),
                work_id,
            ),
        )
    else:
        cursor = connection.execute(
            """INSERT INTO works
               (shelf_id, title, subtitle, description, first_published_year, language,
                cover_url, source_url, metadata_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                shelf_id, record["title"], record.get("subtitle"), record.get("description"),
                record.get("first_published_year"), record.get("language"),
                record.get("cover_url"), record.get("source_url"), _json(record.get("metadata_json")),
            ),
        )
        work_id = int(cursor.lastrowid)

    # The API is authoritative for catalogue relationships; local notes are stored elsewhere.
    for position, author in enumerate(record.get("authors", [])):
        name = str(author["name"]).strip()
        if not name:
            continue
        existing = connection.execute(
            "SELECT id FROM authors WHERE shelf_author_id = ? AND shelf_author_id IS NOT NULL",
            (author.get("id"),),
        ).fetchone() if author.get("id") is not None else None
        if existing is None:
            existing = connection.execute(
                "SELECT id FROM authors WHERE name = ? COLLATE NOCASE", (name,)
            ).fetchone()
        if existing:
            author_id = int(existing["id"])
            if author.get("id") is not None:
                connection.execute(
                    "UPDATE authors SET shelf_author_id = COALESCE(shelf_author_id, ?) WHERE id=?",
                    (author.get("id"), author_id),
                )
        else:
            cursor = connection.execute(
                "INSERT INTO authors (shelf_author_id, name) VALUES (?, ?)",
                (author.get("id"), name),
            )
            author_id = int(cursor.lastrowid)
        connection.execute(
            "INSERT OR IGNORE INTO work_authors (work_id, author_id, position) VALUES (?, ?, ?)",
            (work_id, author_id, position),
        )

    matching_edition_id: int | None = None
    for edition in record.get("editions", []):
        isbn10, isbn13 = edition.get("isbn10"), edition.get("isbn13")
        existing = None
        if isbn13:
            existing = connection.execute(
                "SELECT id, work_id FROM editions WHERE isbn13=?", (isbn13,)
            ).fetchone()
        if existing is None and isbn10:
            existing = connection.execute(
                "SELECT id, work_id FROM editions WHERE isbn10=?", (isbn10,)
            ).fetchone()
        if existing and int(existing["work_id"]) == work_id:
            edition_id: int | None = int(existing["id"])
            connection.execute(
                """UPDATE editions SET publisher=COALESCE(?, publisher),
                   publication_year=COALESCE(?, publication_year),
                   language=COALESCE(?, language), page_count=COALESCE(?, page_count),
                   format=COALESCE(?, format), cover_url=COALESCE(?, cover_url),
                   metadata_json=COALESCE(?, metadata_json) WHERE id=?""",
                (
                    edition.get("publisher"), edition.get("publication_year"),
                    edition.get("language"), edition.get("page_count"), edition.get("format"),
                    edition.get("cover_url"), _json(edition.get("metadata_json")), edition_id,
                ),
            )
        elif existing:
            # A conflicting ISBN already belongs to another work; don't create a duplicate
            # (the database enforces ISBN uniqueness) or attach it to the wrong work.
            edition_id = None
        else:
            cursor = connection.execute(
                """INSERT INTO editions
                   (work_id, isbn10, isbn13, publisher, publication_year, language,
                    page_count, format, cover_url, metadata_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    work_id, isbn10, isbn13, edition.get("publisher"), edition.get("publication_year"),
                    edition.get("language"), edition.get("page_count"), edition.get("format"),
                    edition.get("cover_url"), _json(edition.get("metadata_json")),
                ),
            )
            edition_id = int(cursor.lastrowid)
        if edition is record.get("matching_edition"):
            matching_edition_id = edition_id

    # If no edition object exists, the work can still be collected without an edition reference.
    if not record.get("editions"):
        matching_edition_id = None
    return work_id, matching_edition_id


def add_copy(
    db_path: str,
    record: dict[str, Any],
    *,
    condition: str = "good",
    location: str | None = None,
    acquired_on: str | None = None,
    purchase_price_minor: int | None = None,
    purchase_currency: str | None = None,
    notes: str | None = None,
) -> tuple[int, int]:
    with database(db_path) as connection:
        work_id, edition_id = save_work(connection, record)
        cursor = connection.execute(
            """INSERT INTO copies
               (work_id, edition_id, condition, location, acquired_on,
                purchase_price_minor, purchase_currency, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                work_id, edition_id, condition, location, acquired_on,
                purchase_price_minor, purchase_currency, notes,
            ),
        )
        return work_id, int(cursor.lastrowid)


def add_wishlist(
    db_path: str, record: dict[str, Any], *, priority: int = 3, notes: str | None = None
) -> int:
    with database(db_path) as connection:
        work_id, edition_id = save_work(connection, record)
        cursor = connection.execute(
            "INSERT INTO wishlist (work_id, edition_id, priority, notes) VALUES (?, ?, ?, ?)",
            (work_id, edition_id, priority, notes),
        )
        return int(cursor.lastrowid)


def list_copies(
    db_path: str, *, author: str | None = None, location: str | None = None
) -> list[sqlite3.Row]:
    sql = """SELECT c.id AS copy_id, w.id AS work_id, w.title, w.first_published_year,
                    e.isbn10, e.isbn13, c.condition, c.location, c.acquired_on,
                    GROUP_CONCAT(DISTINCT a.name) AS authors
             FROM copies c JOIN works w ON w.id=c.work_id
             LEFT JOIN editions e ON e.id=c.edition_id
             LEFT JOIN work_authors wa ON wa.work_id=w.id
             LEFT JOIN authors a ON a.id=wa.author_id"""
    clauses: list[str] = []
    params: list[Any] = []
    if author:
        clauses.append("EXISTS (SELECT 1 FROM work_authors wa2 JOIN authors a2 ON a2.id=wa2.author_id WHERE wa2.work_id=w.id AND a2.name LIKE ?)")
        params.append(f"%{author}%")
    if location:
        clauses.append("c.location LIKE ?")
        params.append(f"%{location}%")
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " GROUP BY c.id ORDER BY w.title COLLATE NOCASE, c.id"
    with database(db_path) as connection:
        return list(connection.execute(sql, params))


def get_copy(db_path: str, copy_id: int) -> dict[str, Any] | None:
    with database(db_path) as connection:
        row = connection.execute(
            """SELECT c.*, w.title, w.subtitle, w.description, w.first_published_year,
                      w.language, w.cover_url, w.source_url, e.isbn10, e.isbn13,
                      e.publisher, e.publication_year, e.page_count, e.format,
                      GROUP_CONCAT(DISTINCT a.name) AS authors
               FROM copies c JOIN works w ON w.id=c.work_id
               LEFT JOIN editions e ON e.id=c.edition_id
               LEFT JOIN work_authors wa ON wa.work_id=w.id
               LEFT JOIN authors a ON a.id=wa.author_id
               WHERE c.id=? GROUP BY c.id""",
            (copy_id,),
        ).fetchone()
        return dict(row) if row else None


def update_copy(db_path: str, copy_id: int, **changes: Any) -> bool:
    allowed = {
        "condition", "location", "acquired_on", "purchase_price_minor",
        "purchase_currency", "notes",
    }
    updates = {key: value for key, value in changes.items() if key in allowed}
    if not updates:
        return False
    assignments = ", ".join(f"{key}=?" for key in updates)
    values = [*updates.values(), copy_id]
    with database(db_path) as connection:
        cursor = connection.execute(
            f"UPDATE copies SET {assignments}, updated_at=CURRENT_TIMESTAMP WHERE id=?", values
        )
        return cursor.rowcount > 0


def remove_copy(db_path: str, copy_id: int) -> bool:
    with database(db_path) as connection:
        cursor = connection.execute("DELETE FROM copies WHERE id=?", (copy_id,))
        return cursor.rowcount > 0


def list_wishlist(db_path: str) -> list[sqlite3.Row]:
    with database(db_path) as connection:
        return list(
            connection.execute(
                """SELECT x.id, x.priority, x.notes, w.title, w.first_published_year,
                          e.isbn10, e.isbn13, GROUP_CONCAT(DISTINCT a.name) AS authors
                   FROM wishlist x JOIN works w ON w.id=x.work_id
                   LEFT JOIN editions e ON e.id=x.edition_id
                   LEFT JOIN work_authors wa ON wa.work_id=w.id
                   LEFT JOIN authors a ON a.id=wa.author_id
                   GROUP BY x.id ORDER BY x.priority, w.title COLLATE NOCASE"""
            )
        )


def remove_wishlist(db_path: str, wishlist_id: int) -> bool:
    with database(db_path) as connection:
        cursor = connection.execute("DELETE FROM wishlist WHERE id=?", (wishlist_id,))
        return cursor.rowcount > 0
