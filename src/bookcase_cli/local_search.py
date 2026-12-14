"""Local full-text search backed by SQLite FTS5."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from bookcase_cli.database import database


def fts5_available(db_path: str) -> bool:
    with database(db_path) as con:
        return con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='works_fts'"
        ).fetchone() is not None


def search_local(db_path: str, query: str, *, limit: int = 25) -> list[dict[str, Any]]:
    """Search local bibliographic text; all query tokens must match."""
    if not query.strip():
        raise ValueError("Enter one or more search terms.")
    if not 1 <= limit <= 250:
        raise ValueError("--limit must be between 1 and 250.")
    tokens = re.findall(r"\w+",query,flags=re.UNICODE)
    if not tokens:
        raise ValueError("The search contains no searchable words.")
    match = " AND ".join('"' + token.replace('"','""') + '"' for token in tokens)
    with database(db_path) as con:
        exists = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='works_fts'"
        ).fetchone()
        if exists is None:
            raise RuntimeError(
                "SQLite FTS5 is not available in this Python build; local full-text search is disabled."
            )
        try:
            rows = con.execute(
                """SELECT w.id AS work_id,w.title,w.first_published_year,w.reading_status,
                          f.authors,f.genres,bm25(works_fts) AS rank
                   FROM works_fts f JOIN works w ON w.id=f.work_id
                   WHERE works_fts MATCH ? ORDER BY rank,w.title COLLATE NOCASE LIMIT ?""",
                (match,limit),
            ).fetchall()
        except sqlite3.OperationalError as exc:
            raise ValueError(f"FTS5 search failed: {exc}") from exc
        return [dict(row) for row in rows]
