"""Collection, reading history, genre, and wishlist persistence operations."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from bookcase_cli.database import database


def _json(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _slug(value: str) -> str:
    """Create a compact stable slug for a user-entered genre."""
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", value.casefold())).strip("-")


def _ensure_genre(
    connection: sqlite3.Connection, name: str, slug: str | None = None
) -> int:
    name = name.strip()
    if not name:
        raise ValueError("Genre name cannot be empty.")
    normalized_slug = slug or _slug(name) or None
    row = connection.execute(
        "SELECT id FROM genres WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    if row is None and normalized_slug:
        row = connection.execute(
            "SELECT id FROM genres WHERE slug = ? COLLATE NOCASE", (normalized_slug,)
        ).fetchone()
    if row is None:
        connection.execute(
            "INSERT OR IGNORE INTO genres (name, slug) VALUES (?, ?)", (name, normalized_slug)
        )
        row = connection.execute(
            "SELECT id FROM genres WHERE name = ? COLLATE NOCASE", (name,)
        ).fetchone()
        if row is None and normalized_slug:
            row = connection.execute(
                "SELECT id FROM genres WHERE slug = ? COLLATE NOCASE", (normalized_slug,)
            ).fetchone()
    if row is None:
        raise RuntimeError(f"Could not save genre {name!r}.")
    if normalized_slug:
        slug_owner = connection.execute(
            "SELECT id FROM genres WHERE slug=? COLLATE NOCASE", (normalized_slug,)
        ).fetchone()
        if slug_owner is None or int(slug_owner["id"]) == int(row["id"]):
            connection.execute(
                "UPDATE genres SET slug=COALESCE(slug, ?) WHERE id=?",
                (normalized_slug, int(row["id"])),
            )
    return int(row["id"])


def _save_genres(
    connection: sqlite3.Connection, work_id: int, genres: list[Any]
) -> None:
    """Refresh Shelf genres while leaving user-assigned genres untouched."""
    connection.execute("DELETE FROM work_genres WHERE work_id=? AND source='shelf'", (work_id,))
    for item in genres:
        if isinstance(item, str):
            name, slug = item.strip(), _slug(item)
        elif isinstance(item, dict):
            slug = str(item.get("slug") or "").strip() or None
            name = str(item.get("name") or item.get("label") or item.get("title") or slug or "").strip()
        else:
            name, slug = str(item).strip(), None
        if not name:
            continue
        genre_id = _ensure_genre(connection, name, slug)
        connection.execute(
            "INSERT OR IGNORE INTO work_genres (work_id, genre_id, source) VALUES (?, ?, 'shelf')",
            (work_id, genre_id),
        )


def save_work(connection: sqlite3.Connection, record: dict[str, Any]) -> tuple[int, int | None]:
    """Insert or update a work and its authors/editions/genres; return local IDs."""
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

    _save_genres(connection, work_id, record.get("genres", []))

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


def _collection_filters(
    *, author: str | None, genre: str | None, status: str | None
) -> tuple[list[str], list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if author:
        clauses.append(
            "EXISTS (SELECT 1 FROM work_authors wa2 JOIN authors a2 ON a2.id=wa2.author_id "
            "WHERE wa2.work_id=w.id AND a2.name LIKE ? COLLATE NOCASE)"
        )
        params.append(f"%{author}%")
    if genre:
        slug = _slug(genre)
        if slug:
            clauses.append(
                "EXISTS (SELECT 1 FROM work_genres wg2 JOIN genres g2 ON g2.id=wg2.genre_id "
                "WHERE wg2.work_id=w.id AND (g2.name LIKE ? COLLATE NOCASE "
                "OR g2.slug LIKE ? COLLATE NOCASE))"
            )
            params.extend((f"%{genre}%", f"%{slug}%"))
        else:
            clauses.append(
                "EXISTS (SELECT 1 FROM work_genres wg2 JOIN genres g2 ON g2.id=wg2.genre_id "
                "WHERE wg2.work_id=w.id AND g2.name LIKE ? COLLATE NOCASE)"
            )
            params.append(f"%{genre}%")
    if status:
        clauses.append("w.reading_status = ?")
        params.append(status)
    return clauses, params


def list_works(
    db_path: str,
    *,
    author: str | None = None,
    genre: str | None = None,
    status: str | None = None,
) -> list[sqlite3.Row]:
    """List all bibliographic works, including works without physical copies."""
    sql = """SELECT w.id AS work_id, w.title, w.first_published_year, w.reading_status,
                    GROUP_CONCAT(DISTINCT a.name) AS authors,
                    GROUP_CONCAT(DISTINCT g.name) AS genres,
                    COUNT(DISTINCT e.id) AS editions,
                    COUNT(DISTINCT c.id) AS copies,
                    COUNT(DISTINCT rl.id) AS sessions,
                    MAX(CASE WHEN rl.status='finished' THEN rl.finished_on END) AS last_finished,
                    (SELECT ROUND(AVG(rating), 2) FROM reading_log r2
                     WHERE r2.work_id=w.id AND r2.status='finished' AND r2.rating IS NOT NULL)
                     AS average_rating
             FROM works w
             LEFT JOIN editions e ON e.work_id=w.id
             LEFT JOIN copies c ON c.work_id=w.id
             LEFT JOIN work_authors wa ON wa.work_id=w.id
             LEFT JOIN authors a ON a.id=wa.author_id
             LEFT JOIN work_genres wg ON wg.work_id=w.id
             LEFT JOIN genres g ON g.id=wg.genre_id
             LEFT JOIN reading_log rl ON rl.work_id=w.id"""
    clauses, params = _collection_filters(author=author, genre=genre, status=status)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " GROUP BY w.id ORDER BY w.title COLLATE NOCASE, w.id"
    with database(db_path) as connection:
        return list(connection.execute(sql, params))


def list_copies(
    db_path: str,
    *,
    author: str | None = None,
    genre: str | None = None,
    status: str | None = None,
    location: str | None = None,
) -> list[sqlite3.Row]:
    sql = """SELECT c.id AS copy_id, w.id AS work_id, w.title, w.first_published_year,
                    e.isbn10, e.isbn13, c.condition, c.location, c.acquired_on,
                    w.reading_status,
                    GROUP_CONCAT(DISTINCT a.name) AS authors,
                    GROUP_CONCAT(DISTINCT g.name) AS genres,
                    (SELECT ROUND(AVG(rl.rating), 2) FROM reading_log rl
                     WHERE rl.work_id=w.id AND rl.status='finished' AND rl.rating IS NOT NULL)
                     AS average_rating
             FROM copies c JOIN works w ON w.id=c.work_id
             LEFT JOIN editions e ON e.id=c.edition_id
             LEFT JOIN work_authors wa ON wa.work_id=w.id
             LEFT JOIN authors a ON a.id=wa.author_id
             LEFT JOIN work_genres wg ON wg.work_id=w.id
             LEFT JOIN genres g ON g.id=wg.genre_id"""
    clauses, params = _collection_filters(author=author, genre=genre, status=status)
    if location:
        clauses.append("c.location LIKE ? COLLATE NOCASE")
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
                      w.language, w.cover_url, w.source_url, w.reading_status,
                      e.isbn10, e.isbn13, e.publisher, e.publication_year, e.page_count, e.format,
                      GROUP_CONCAT(DISTINCT a.name) AS authors,
                      GROUP_CONCAT(DISTINCT g.name) AS genres,
                      (SELECT ROUND(AVG(rl.rating), 2) FROM reading_log rl
                       WHERE rl.work_id=w.id AND rl.status='finished' AND rl.rating IS NOT NULL)
                       AS average_rating
               FROM copies c JOIN works w ON w.id=c.work_id
               LEFT JOIN editions e ON e.id=c.edition_id
               LEFT JOIN work_authors wa ON wa.work_id=w.id
               LEFT JOIN authors a ON a.id=wa.author_id
               LEFT JOIN work_genres wg ON wg.work_id=w.id
               LEFT JOIN genres g ON g.id=wg.genre_id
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


def add_work_genre(db_path: str, copy_id: int, genre: str) -> bool:
    """Attach a user-managed genre to the work represented by a physical copy."""
    with database(db_path) as connection:
        row = connection.execute("SELECT work_id FROM copies WHERE id=?", (copy_id,)).fetchone()
        if row is None:
            return False
        genre_id = _ensure_genre(connection, genre)
        connection.execute(
            "INSERT OR IGNORE INTO work_genres (work_id, genre_id, source) VALUES (?, ?, 'user')",
            (int(row["work_id"]), genre_id),
        )
        return True


def remove_work_genre(db_path: str, copy_id: int, genre: str) -> bool:
    """Remove a genre association from a work, whether imported or user-managed."""
    with database(db_path) as connection:
        row = connection.execute("SELECT work_id FROM copies WHERE id=?", (copy_id,)).fetchone()
        if row is None:
            return False
        cursor = connection.execute(
            """DELETE FROM work_genres WHERE work_id=? AND genre_id IN
               (SELECT id FROM genres WHERE name=? COLLATE NOCASE OR slug=? COLLATE NOCASE)""",
            (int(row["work_id"]), genre, _slug(genre)),
        )
        return cursor.rowcount > 0


def list_genres(db_path: str) -> list[sqlite3.Row]:
    with database(db_path) as connection:
        return list(
            connection.execute(
                """SELECT g.id, g.name, g.slug,
                          COUNT(DISTINCT wg.work_id) AS work_count,
                          COUNT(DISTINCT c.id) AS copy_count
                   FROM genres g
                   LEFT JOIN work_genres wg ON wg.genre_id=g.id
                   LEFT JOIN copies c ON c.work_id=wg.work_id
                   GROUP BY g.id ORDER BY g.name COLLATE NOCASE"""
            )
        )


def start_reading(db_path: str, copy_id: int, started_on: str) -> int:
    """Start a reading session for a copy; one active session per work is allowed."""
    with database(db_path) as connection:
        copy = connection.execute("SELECT work_id FROM copies WHERE id=?", (copy_id,)).fetchone()
        if copy is None:
            raise ValueError(f"Copy #{copy_id} was not found.")
        work_id = int(copy["work_id"])
        active = connection.execute(
            "SELECT id FROM reading_log WHERE work_id=? AND status='reading'", (work_id,)
        ).fetchone()
        if active:
            raise ValueError(f"Work already has an active reading session (#{active['id']}).")
        cursor = connection.execute(
            """INSERT INTO reading_log (work_id, copy_id, status, started_on)
               VALUES (?, ?, 'reading', ?)""",
            (work_id, copy_id, started_on),
        )
        connection.execute(
            "UPDATE works SET reading_status='reading', updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (work_id,),
        )
        return int(cursor.lastrowid)


def finish_reading(
    db_path: str,
    reading_id: int,
    finished_on: str,
    *,
    rating: int | None = None,
    review: str | None = None,
) -> bool:
    """Finish an active session and optionally record its rating and review."""
    if rating is not None and not 1 <= rating <= 5:
        raise ValueError("Rating must be between 1 and 5.")
    with database(db_path) as connection:
        row = connection.execute(
            "SELECT work_id, started_on FROM reading_log WHERE id=? AND status='reading'",
            (reading_id,),
        ).fetchone()
        if row is None:
            return False
        if finished_on < row["started_on"]:
            raise ValueError("Finish date cannot be earlier than the start date.")
        connection.execute(
            """UPDATE reading_log SET status='finished', finished_on=?,
               rating=COALESCE(?, rating), review=COALESCE(?, review),
               updated_at=CURRENT_TIMESTAMP WHERE id=?""",
            (finished_on, rating, review, reading_id),
        )
        connection.execute(
            "UPDATE works SET reading_status='read', updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (int(row["work_id"]),),
        )
        return True


def abandon_reading(
    db_path: str, reading_id: int, abandoned_on: str, *, review: str | None = None
) -> bool:
    """Mark an active reading session as abandoned."""
    with database(db_path) as connection:
        row = connection.execute(
            "SELECT work_id, started_on FROM reading_log WHERE id=? AND status='reading'",
            (reading_id,),
        ).fetchone()
        if row is None:
            return False
        if abandoned_on < row["started_on"]:
            raise ValueError("End date cannot be earlier than the start date.")
        connection.execute(
            """UPDATE reading_log SET status='abandoned', finished_on=?, review=COALESCE(?, review),
               updated_at=CURRENT_TIMESTAMP WHERE id=?""",
            (abandoned_on, review, reading_id),
        )
        connection.execute(
            "UPDATE works SET reading_status='abandoned', updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (int(row["work_id"]),),
        )
        return True


def update_reading_review(
    db_path: str, reading_id: int, *, rating: int | None = None, review: str | None = None
) -> bool:
    """Update rating/review fields on an existing reading session."""
    if rating is not None and not 1 <= rating <= 5:
        raise ValueError("Rating must be between 1 and 5.")
    if rating is None and review is None:
        raise ValueError("Provide a rating or review to update.")
    updates: dict[str, Any] = {}
    if rating is not None:
        updates["rating"] = rating
    if review is not None:
        updates["review"] = review
    assignments = ", ".join(f"{column}=?" for column in updates)
    values = [*updates.values(), reading_id]
    with database(db_path) as connection:
        cursor = connection.execute(
            f"UPDATE reading_log SET {assignments}, updated_at=CURRENT_TIMESTAMP WHERE id=?", values
        )
        return cursor.rowcount > 0


def list_reading_status(
    db_path: str,
    *,
    status: str | None = None,
    author: str | None = None,
    genre: str | None = None,
) -> list[sqlite3.Row]:
    sql = """SELECT w.id AS work_id, w.title, w.reading_status,
                    COUNT(DISTINCT c.id) AS copies,
                    GROUP_CONCAT(DISTINCT a.name) AS authors,
                    GROUP_CONCAT(DISTINCT g.name) AS genres,
                    COUNT(DISTINCT rl.id) AS sessions,
                    MAX(CASE WHEN rl.status='finished' THEN rl.finished_on END) AS last_finished,
                    (SELECT ROUND(AVG(rating), 2) FROM reading_log r2
                     WHERE r2.work_id=w.id AND r2.status='finished' AND r2.rating IS NOT NULL)
                     AS average_rating
             FROM works w JOIN copies c ON c.work_id=w.id
             LEFT JOIN work_authors wa ON wa.work_id=w.id
             LEFT JOIN authors a ON a.id=wa.author_id
             LEFT JOIN work_genres wg ON wg.work_id=w.id
             LEFT JOIN genres g ON g.id=wg.genre_id
             LEFT JOIN reading_log rl ON rl.work_id=w.id"""
    clauses, params = _collection_filters(author=author, genre=genre, status=status)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " GROUP BY w.id ORDER BY w.title COLLATE NOCASE"
    with database(db_path) as connection:
        return list(connection.execute(sql, params))


def list_reading_history(
    db_path: str,
    *,
    status: str | None = None,
    author: str | None = None,
    genre: str | None = None,
) -> list[sqlite3.Row]:
    sql = """SELECT rl.id AS reading_id, rl.status, rl.started_on, rl.finished_on,
                    rl.rating, rl.review, w.id AS work_id, w.title, c.id AS copy_id,
                    GROUP_CONCAT(DISTINCT a.name) AS authors,
                    GROUP_CONCAT(DISTINCT g.name) AS genres
             FROM reading_log rl JOIN works w ON w.id=rl.work_id
             LEFT JOIN copies c ON c.id=rl.copy_id
             LEFT JOIN work_authors wa ON wa.work_id=w.id
             LEFT JOIN authors a ON a.id=wa.author_id
             LEFT JOIN work_genres wg ON wg.work_id=w.id
             LEFT JOIN genres g ON g.id=wg.genre_id"""
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("rl.status=?")
        params.append(status)
    if author:
        clauses.append(
            "EXISTS (SELECT 1 FROM work_authors wa2 JOIN authors a2 ON a2.id=wa2.author_id "
            "WHERE wa2.work_id=w.id AND a2.name LIKE ? COLLATE NOCASE)"
        )
        params.append(f"%{author}%")
    if genre:
        slug = _slug(genre)
        if slug:
            clauses.append(
                "EXISTS (SELECT 1 FROM work_genres wg2 JOIN genres g2 ON g2.id=wg2.genre_id "
                "WHERE wg2.work_id=w.id AND (g2.name LIKE ? COLLATE NOCASE "
                "OR g2.slug LIKE ? COLLATE NOCASE))"
            )
            params.extend((f"%{genre}%", f"%{slug}%"))
        else:
            clauses.append(
                "EXISTS (SELECT 1 FROM work_genres wg2 JOIN genres g2 ON g2.id=wg2.genre_id "
                "WHERE wg2.work_id=w.id AND g2.name LIKE ? COLLATE NOCASE)"
            )
            params.append(f"%{genre}%")
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " GROUP BY rl.id ORDER BY rl.started_on DESC, rl.id DESC"
    with database(db_path) as connection:
        return list(connection.execute(sql, params))


def collection_stats(db_path: str, *, year: int | None = None) -> dict[str, Any]:
    """Return local collection and reading statistics."""
    from datetime import date

    selected_year = year if year is not None else date.today().year
    with database(db_path) as connection:
        summary = connection.execute(
            """SELECT
                 (SELECT COUNT(*) FROM copies) AS owned_copies,
                 (SELECT COUNT(DISTINCT work_id) FROM copies) AS unique_works,
                 (SELECT COUNT(DISTINCT wa.author_id) FROM work_authors wa
                    WHERE wa.work_id IN (SELECT DISTINCT work_id FROM copies)) AS authors,
                 (SELECT COUNT(DISTINCT wg.genre_id) FROM work_genres wg
                    WHERE wg.work_id IN (SELECT DISTINCT work_id FROM copies)) AS genres,
                 (SELECT COUNT(*) FROM wishlist) AS wishlist_entries,
                 (SELECT COUNT(*) FROM works WHERE reading_status='unread'
                    AND id IN (SELECT work_id FROM copies)) AS unread_works,
                 (SELECT COUNT(*) FROM works WHERE reading_status='reading'
                    AND id IN (SELECT work_id FROM copies)) AS currently_reading,
                 (SELECT COUNT(*) FROM works WHERE reading_status='read'
                    AND id IN (SELECT work_id FROM copies)) AS read_works,
                 (SELECT COUNT(*) FROM works WHERE reading_status='abandoned'
                    AND id IN (SELECT work_id FROM copies)) AS abandoned_works,
                 (SELECT COUNT(*) FROM reading_log) AS reading_sessions,
                 (SELECT COUNT(*) FROM reading_log WHERE status='finished') AS finished_sessions,
                 (SELECT COUNT(*) FROM reading_log WHERE status='abandoned') AS abandoned_sessions,
                 (SELECT COUNT(rating) FROM reading_log WHERE status='finished') AS ratings_count,
                 (SELECT ROUND(AVG(rating), 2) FROM reading_log
                    WHERE status='finished' AND rating IS NOT NULL) AS average_rating,
                 (SELECT COUNT(*) FROM reading_log WHERE status='finished'
                    AND finished_on >= ? AND finished_on < ?) AS finished_in_year""",
            (f"{selected_year:04d}-01-01", f"{selected_year + 1:04d}-01-01"),
        ).fetchone()
        distribution = {
            int(row["rating"]): int(row["count"])
            for row in connection.execute(
                """SELECT rating, COUNT(*) AS count FROM reading_log
                   WHERE status='finished' AND rating IS NOT NULL GROUP BY rating ORDER BY rating"""
            )
        }
        result = dict(summary)
        result["rating_distribution"] = {rating: distribution.get(rating, 0) for rating in range(1, 6)}
        result["year"] = selected_year
        return result
