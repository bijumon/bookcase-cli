"""SQLite database setup, schema migrations, and connection helpers."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path
from typing import Iterator

SCHEMA_VERSION = 3


def default_database_path() -> Path:
    """Return the XDG-compliant default database path."""
    data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(data_home).expanduser() if data_home else Path.home() / ".local" / "share"
    return base / "bookcase" / "library.sqlite3"


def connect(path: str | Path) -> sqlite3.Connection:
    """Open a configured SQLite connection."""
    db_path = Path(path).expanduser()
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(db_path))
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def initialize(path: str | Path) -> Path:
    """Create a database or apply sequential schema migrations."""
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
    return db_path


@contextmanager
def database(path: str | Path) -> Iterator[sqlite3.Connection]:
    """Yield an initialized connection and commit or roll back atomically."""
    initialize(path)
    connection = connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()
