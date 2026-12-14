import sqlite3

from bookcase_cli.database import initialize


def test_v1_database_migrates_without_losing_collection(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE works (
            id INTEGER PRIMARY KEY, shelf_id INTEGER UNIQUE, title TEXT NOT NULL,
            subtitle TEXT, description TEXT, first_published_year INTEGER, language TEXT,
            cover_url TEXT, source_url TEXT, metadata_json TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE copies (
            id INTEGER PRIMARY KEY, work_id INTEGER NOT NULL REFERENCES works(id),
            edition_id INTEGER, condition TEXT NOT NULL DEFAULT 'good', location TEXT,
            acquired_on TEXT, purchase_price_minor INTEGER, purchase_currency TEXT,
            notes TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO works (id, shelf_id, title) VALUES (4, 9004, 'Legacy Book');
        INSERT INTO copies (id, work_id, location) VALUES (8, 4, 'Old shelf');
        PRAGMA user_version = 1;
        """
    )
    connection.commit()
    connection.close()

    initialize(path)
    with sqlite3.connect(path) as migrated:
        assert migrated.execute("PRAGMA user_version").fetchone()[0] == 5
        assert migrated.execute(
            "SELECT title, reading_status FROM works WHERE id=4"
        ).fetchone() == ("Legacy Book", "unread")
        assert migrated.execute(
            "SELECT location FROM copies WHERE id=8"
        ).fetchone() == ("Old shelf",)
        tables = {
            row[0] for row in migrated.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {"genres", "work_genres", "reading_log", "series", "work_series", "loans", "cover_cache", "external_ids"} <= tables



def test_v2_database_migrates_through_v4(tmp_path):
    path = tmp_path / "v2.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE works (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL
            );
            INSERT INTO works (id, title) VALUES (12, 'Version Two Book');
            PRAGMA user_version = 2;
            """
        )

    initialize(path)
    with sqlite3.connect(path) as migrated:
        assert migrated.execute("PRAGMA user_version").fetchone()[0] == 5
        assert migrated.execute("SELECT title FROM works WHERE id=12").fetchone() == (
            "Version Two Book",
        )
        tables = {
            row[0]
            for row in migrated.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert {"series", "work_series", "loans", "cover_cache", "external_ids"} <= tables



def test_v3_database_migrates_to_v4(tmp_path):
    path = tmp_path / "v3.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE works (id INTEGER PRIMARY KEY, title TEXT NOT NULL);
            CREATE TABLE copies (id INTEGER PRIMARY KEY, work_id INTEGER NOT NULL);
            INSERT INTO works (id,title) VALUES (5,'Migration Book');
            INSERT INTO copies (id,work_id) VALUES (7,5);
            PRAGMA user_version=3;
            """
        )
    initialize(path)
    with sqlite3.connect(path) as migrated:
        assert migrated.execute("PRAGMA user_version").fetchone()[0] == 5
        assert migrated.execute("SELECT title FROM works WHERE id=5").fetchone() == ("Migration Book",)
        tables = {row[0] for row in migrated.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"loans", "cover_cache", "external_ids"} <= tables
