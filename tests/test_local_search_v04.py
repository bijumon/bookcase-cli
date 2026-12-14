import pytest

from bookcase_cli.database import database
from bookcase_cli.local_search import search_local
from bookcase_cli.repository import add_copy


def test_local_search_finds_titles_and_associated_authors(db_path):
    with database(str(db_path)) as con:
        available = con.execute(
            "SELECT 1 FROM sqlite_master WHERE name='works_fts'"
        ).fetchone()
    if available is None:
        pytest.skip("SQLite build does not include FTS5")
    record = {
        "shelf_id": 77331, "title": "The Clockwork Garden", "subtitle": None,
        "description": "A quiet mystery beneath a brass observatory.",
        "first_published_year": 2021, "language": "en", "cover_url": None,
        "source_url": None, "authors": [{"id": 12, "name": "Ada Example"}],
        "genres": [{"name": "Mystery", "slug": "mystery"}], "editions": [],
        "matching_edition": None, "metadata_json": None,
    }
    add_copy(str(db_path),record)
    assert search_local(str(db_path),"clockwork")[0]["title"] == "The Clockwork Garden"
    assert search_local(str(db_path),"Ada Example")[0]["authors"] == "Ada Example"
