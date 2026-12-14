from bookcase_cli.discovery import add_to_series, list_series, remove_from_series
from bookcase_cli.repository import add_copy


def record():
    return {
        "shelf_id": 99123, "title": "Test Novel", "subtitle": None,
        "description": None, "first_published_year": 2020, "language": "en",
        "cover_url": None, "source_url": None,
        "authors": [{"id": 91, "name": "Example Author"}],
        "genres": [{"name": "Fantasy", "slug": "fantasy"}],
        "editions": [], "matching_edition": None, "metadata_json": None,
    }


def test_series_membership_and_order(db_path):
    _, copy_id = add_copy(str(db_path), record())
    assert add_to_series(str(db_path), copy_id, "The Example Cycle", 1)
    rows = list_series(str(db_path), "The Example Cycle")
    assert len(rows) == 1
    assert rows[0]["title"] == "Test Novel"
    assert rows[0]["position"] == 1
    assert list_series(str(db_path))[0]["works"] == 1
    assert remove_from_series(str(db_path), copy_id, "The Example Cycle")
    assert list_series(str(db_path), "The Example Cycle") == []


def test_series_membership_updates_position(db_path):
    _, copy_id = add_copy(str(db_path), record())
    assert add_to_series(str(db_path), copy_id, "Cycle", 2)
    assert add_to_series(str(db_path), copy_id, "Cycle", 4)
    assert list_series(str(db_path), "Cycle")[0]["position"] == 4
