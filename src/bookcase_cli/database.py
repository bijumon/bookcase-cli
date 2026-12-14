"""SQLite database setup, schema migrations, and connection helpers."""
from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path

SCHEMA_VERSION = 5


def default_database_path() -> Path:
    data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(data_home).expanduser() if data_home else Path.home() / ".local" / "share"
    return base / "bookcase" / "library.sqlite3"


def connect(path: str | Path) -> sqlite3.Connection:
    db_path = Path(path).expanduser()
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(db_path))
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def _fts_refresh_sql(work_id: str) -> str:
    return f"""
        DELETE FROM works_fts WHERE work_id={work_id};
        INSERT INTO works_fts(work_id,title,subtitle,description,authors,genres)
        SELECT w.id,w.title,COALESCE(w.subtitle,''),COALESCE(w.description,''),
          COALESCE((SELECT group_concat(a.name,' ') FROM work_authors wa
                    JOIN authors a ON a.id=wa.author_id WHERE wa.work_id=w.id),''),
          COALESCE((SELECT group_concat(g.name,' ') FROM work_genres wg
                    JOIN genres g ON g.id=wg.genre_id WHERE wg.work_id=w.id),'')
        FROM works w WHERE w.id={work_id};
    """


def _ensure_fts5(connection: sqlite3.Connection) -> None:
    try:
        connection.execute(
            """CREATE VIRTUAL TABLE IF NOT EXISTS works_fts USING fts5(
               work_id UNINDEXED,title,subtitle,description,authors,genres,
               tokenize='unicode61 remove_diacritics 2')"""
        )
    except sqlite3.OperationalError:
        return
    required={"works","work_authors","authors","work_genres","genres"}
    present={r["name"] for r in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    )}
    # Small hand-built legacy test databases may omit relation tables.
    if not required <= present:
        return
    new_work=_fts_refresh_sql("NEW.id")
    old_work=_fts_refresh_sql("OLD.id")
    new_link=_fts_refresh_sql("NEW.work_id")
    old_link=_fts_refresh_sql("OLD.work_id")
    connection.executescript(f"""
    CREATE TRIGGER IF NOT EXISTS works_fts_ai AFTER INSERT ON works BEGIN
      {new_work}
    END;
    CREATE TRIGGER IF NOT EXISTS works_fts_au AFTER UPDATE ON works BEGIN
      {old_work}
      {new_work}
    END;
    CREATE TRIGGER IF NOT EXISTS works_fts_ad AFTER DELETE ON works BEGIN
      DELETE FROM works_fts WHERE work_id=OLD.id;
    END;
    CREATE TRIGGER IF NOT EXISTS work_authors_fts_ai AFTER INSERT ON work_authors BEGIN
      {new_link}
    END;
    CREATE TRIGGER IF NOT EXISTS work_authors_fts_ad AFTER DELETE ON work_authors BEGIN
      {old_link}
    END;
    CREATE TRIGGER IF NOT EXISTS work_genres_fts_ai AFTER INSERT ON work_genres BEGIN
      {new_link}
    END;
    CREATE TRIGGER IF NOT EXISTS work_genres_fts_ad AFTER DELETE ON work_genres BEGIN
      {old_link}
    END;
    """)
    if connection.execute("SELECT COUNT(*) FROM works_fts").fetchone()[0] == 0:
        for row in connection.execute("SELECT id FROM works").fetchall():
            connection.executescript(_fts_refresh_sql(str(int(row["id"]))))


def initialize(path: str | Path) -> Path:
    db_path = Path(path).expanduser()
    with connect(db_path) as connection:
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if version > SCHEMA_VERSION:
            raise RuntimeError(
                f"Database schema version {version} is newer than this program supports "
                f"(maximum {SCHEMA_VERSION})."
            )
        if version == 0:
            schema = files("bookcase_cli").joinpath("schema.sql").read_text(encoding="utf-8")
            connection.executescript(schema)
            version = SCHEMA_VERSION
        if version == 1:
            migration = files("bookcase_cli").joinpath(
                "migrations", "002_reading_management.sql"
            ).read_text(encoding="utf-8")
            connection.executescript(migration)
            version = 2
        if version == 2:
            migration = files("bookcase_cli").joinpath(
                "migrations", "003_book_discovery.sql"
            ).read_text(encoding="utf-8")
            connection.executescript(migration)
            version = 3
        if version == 3:
            migration = files("bookcase_cli").joinpath(
                "migrations", "004_collection_utilities.sql"
            ).read_text(encoding="utf-8")
            connection.executescript(migration)
            version = 4
        if version == 4:
            migration = files("bookcase_cli").joinpath(
                "migrations", "005_external_ids.sql"
            ).read_text(encoding="utf-8")
            connection.executescript(migration)
        _ensure_fts5(connection)
    return db_path


@contextmanager
def database(path: str | Path) -> Iterator[sqlite3.Connection]:
    initialize(path)
    connection = connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()
