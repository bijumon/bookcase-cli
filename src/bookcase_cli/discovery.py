"""Book discovery queries and locally curated series."""

from __future__ import annotations

from bookcase_cli.catalogue import search_books
from bookcase_cli.database import database


def add_to_series(db_path: str, copy_id: int, name: str, position: int | None = None) -> bool:
    name = name.strip()
    if not name:
        raise ValueError("Series name cannot be empty.")
    with database(db_path) as con:
        row = con.execute("SELECT work_id FROM copies WHERE id=?", (copy_id,)).fetchone()
        if row is None:
            return False
        con.execute("INSERT OR IGNORE INTO series(name) VALUES (?)", (name,))
        sid = con.execute(
            "SELECT id FROM series WHERE name=? COLLATE NOCASE", (name,)
        ).fetchone()[0]
        con.execute(
            """INSERT INTO work_series(work_id,series_id,position) VALUES (?,?,?)
               ON CONFLICT(work_id,series_id) DO UPDATE SET position=excluded.position""",
            (row["work_id"], sid, position),
        )
        return True


def remove_from_series(db_path: str, copy_id: int, name: str) -> bool:
    with database(db_path) as con:
        row = con.execute("SELECT work_id FROM copies WHERE id=?", (copy_id,)).fetchone()
        if row is None:
            return False
        cur = con.execute(
            """DELETE FROM work_series WHERE work_id=? AND series_id IN
               (SELECT id FROM series WHERE name=? COLLATE NOCASE)""",
            (row["work_id"], name),
        )
        return cur.rowcount > 0


def list_series(db_path: str, name: str | None = None) -> list[dict]:
    with database(db_path) as con:
        if name:
            rows = con.execute(
                """SELECT s.name,w.id work_id,w.title,ws.position,
                   GROUP_CONCAT(DISTINCT a.name) authors FROM series s
                   JOIN work_series ws ON ws.series_id=s.id JOIN works w ON w.id=ws.work_id
                   LEFT JOIN work_authors wa ON wa.work_id=w.id LEFT JOIN authors a ON a.id=wa.author_id
                   WHERE s.name=? COLLATE NOCASE GROUP BY w.id
                   ORDER BY ws.position IS NULL,ws.position,w.title""",
                (name,),
            )
        else:
            rows = con.execute(
                """SELECT s.name,COUNT(DISTINCT ws.work_id) works
                   FROM series s LEFT JOIN work_series ws ON ws.series_id=s.id
                   GROUP BY s.id ORDER BY s.name COLLATE NOCASE"""
            )
        return [dict(row) for row in rows]


def _owned_ids(db_path: str) -> set[int]:
    with database(db_path) as con:
        return {
            int(row[0])
            for row in con.execute(
                "SELECT shelf_id FROM works WHERE shelf_id IS NOT NULL "
                "AND id IN (SELECT work_id FROM copies)"
            )
        }


def author_bibliography(author: str, limit: int = 50) -> list[dict]:
    return search_books(author, limit=limit)


def similar_books(db_path: str, copy_id: int, limit: int = 10) -> list[dict]:
    with database(db_path) as con:
        row = con.execute(
            """SELECT w.title,GROUP_CONCAT(DISTINCT g.name) genres,
                      GROUP_CONCAT(DISTINCT a.name) authors FROM copies c JOIN works w ON w.id=c.work_id
               LEFT JOIN work_genres wg ON wg.work_id=w.id LEFT JOIN genres g ON g.id=wg.genre_id
               LEFT JOIN work_authors wa ON wa.work_id=w.id LEFT JOIN authors a ON a.id=wa.author_id
               WHERE c.id=? GROUP BY w.id""",
            (copy_id,),
        ).fetchone()
    if row is None:
        raise ValueError(f"Copy #{copy_id} was not found.")
    terms = [item.strip() for item in (row["genres"] or "").split(",") if item.strip()]
    if not terms:
        terms = [item.strip() for item in (row["authors"] or "").split(",") if item.strip()]
    if not terms:
        raise ValueError("The work has no author or genre metadata.")
    candidates = [
        book for term in terms[:3] for book in search_books(term, limit=limit)
    ]
    return _deduplicate(db_path, candidates, limit)


def recommendations(db_path: str, limit: int = 10) -> list[dict]:
    with database(db_path) as con:
        genres = [
            row[0]
            for row in con.execute(
                """SELECT g.name FROM genres g
                   JOIN work_genres wg ON wg.genre_id=g.id JOIN copies c ON c.work_id=wg.work_id
                   GROUP BY g.id ORDER BY COUNT(DISTINCT c.work_id) DESC LIMIT 5"""
            )
        ]
        authors = [
            row[0]
            for row in con.execute(
                """SELECT a.name FROM authors a
                   JOIN work_authors wa ON wa.author_id=a.id JOIN copies c ON c.work_id=wa.work_id
                   GROUP BY a.id ORDER BY COUNT(DISTINCT c.work_id) DESC LIMIT 3"""
            )
        ]
    if not genres and not authors:
        raise ValueError("Add books with author or genre metadata first.")
    candidates = [
        book for term in genres + authors for book in search_books(term, limit=limit)
    ]
    return _deduplicate(db_path, candidates, limit)


def _deduplicate(db_path: str, candidates: list[dict], limit: int) -> list[dict]:
    seen = _owned_ids(db_path)
    output = []
    for item in candidates:
        shelf_id = item.get("shelf_id")
        if shelf_id is not None and shelf_id in seen:
            continue
        key = shelf_id if shelf_id is not None else (item.get("title") or "").casefold()
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
        if len(output) >= limit:
            break
    return output
