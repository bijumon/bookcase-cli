import pytest

from bookcase_cli.repository import (
    abandon_reading,
    add_copy,
    add_work_genre,
    collection_stats,
    finish_reading,
    list_copies,
    list_genres,
    list_reading_history,
    start_reading,
    update_reading_review,
)


def sample_record():
    edition = {
        "isbn10": None,
        "isbn13": "9780441013593",
        "publisher": "Ace",
        "publication_year": 2005,
        "language": "en",
        "page_count": 896,
        "format": "Paperback",
        "cover_url": None,
        "metadata_json": None,
    }
    return {
        "shelf_id": 12345,
        "title": "Dune",
        "subtitle": None,
        "description": "A science-fiction novel.",
        "first_published_year": 1965,
        "language": "en",
        "cover_url": None,
        "source_url": "https://shlf.bid/b/12345/en",
        "authors": [{"id": 77, "name": "Frank Herbert"}],
        "genres": [{"name": "Science Fiction", "slug": "science-fiction"}],
        "editions": [edition],
        "matching_edition": edition,
        "metadata_json": None,
    }


def test_genres_import_and_filter_by_name_or_slug(db_path):
    add_copy(str(db_path), sample_record())
    assert len(list_copies(str(db_path), author="Herbert", genre="science-fiction")) == 1
    assert len(list_copies(str(db_path), genre="fantasy")) == 0
    assert list_genres(str(db_path))[0]["slug"] == "science-fiction"


def test_manual_genres_and_reading_lifecycle(db_path):
    _, copy_id = add_copy(str(db_path), sample_record())
    assert add_work_genre(str(db_path), copy_id, "Space Opera")
    session_id = start_reading(str(db_path), copy_id, "2026-02-01")
    with pytest.raises(ValueError, match="active reading session"):
        start_reading(str(db_path), copy_id, "2026-02-02")
    assert finish_reading(
        str(db_path), session_id, "2026-02-10", rating=5, review="A classic."
    )
    history = list_reading_history(str(db_path), status="finished")
    assert history[0]["rating"] == 5
    assert history[0]["review"] == "A classic."
    assert list_copies(str(db_path), genre="space-opera", status="read")
    assert len(list_reading_history(str(db_path))) == 1


def test_reread_review_update_and_statistics(db_path):
    _, copy_id = add_copy(str(db_path), sample_record())
    first = start_reading(str(db_path), copy_id, "2026-03-01")
    assert finish_reading(str(db_path), first, "2026-03-08", rating=4)
    second = start_reading(str(db_path), copy_id, "2026-04-01")
    assert update_reading_review(str(db_path), second, review="Notes while rereading")
    assert finish_reading(str(db_path), second, "2026-04-09")
    sessions = list_reading_history(str(db_path))
    assert len(sessions) == 2
    assert sessions[0]["review"] == "Notes while rereading"
    stats = collection_stats(str(db_path), year=2026)
    assert stats["owned_copies"] == 1
    assert stats["read_works"] == 1
    assert stats["finished_sessions"] == 2
    assert stats["finished_in_year"] == 2
    assert stats["average_rating"] == 4.0


def test_abandoned_session_updates_status(db_path):
    _, copy_id = add_copy(str(db_path), sample_record())
    session_id = start_reading(str(db_path), copy_id, "2026-05-01")
    assert abandon_reading(str(db_path), session_id, "2026-05-03", review="Not for me")
    assert list_copies(str(db_path), status="abandoned")
    assert list_reading_history(str(db_path), status="abandoned")[0]["review"] == "Not for me"
