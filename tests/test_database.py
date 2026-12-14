import sqlite3

from bookcase_cli.database import initialize


def test_initialize_creates_schema_and_is_idempotent(db_path):
    initialize(db_path)
    initialize(db_path)
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 5
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    assert {
        "works", "authors", "work_authors", "editions", "copies", "wishlist",
        "genres", "work_genres", "reading_log", "series", "work_series", "loans", "cover_cache",
        "external_ids",
    } <= tables


def test_foreign_keys_are_enabled(db_path):
    initialize(db_path)
    from bookcase_cli.database import connect

    connection = connect(db_path)
    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        connection.close()
