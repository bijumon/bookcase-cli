from bookcase_cli.database import database
from bookcase_cli.repository import (
    add_copy,
    add_wishlist,
    get_copy,
    list_copies,
    list_wishlist,
    list_works,
    remove_copy,
    remove_wishlist,
    update_copy,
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
        "metadata_json": {"sample": True},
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
        "editions": [edition],
        "matching_edition": edition,
        "metadata_json": {"id": 12345},
    }


def test_add_and_list_copy(db_path):
    work_id, copy_id = add_copy(str(db_path), sample_record(), location="Shelf A")
    record = get_copy(str(db_path), copy_id)
    assert record["work_id"] == work_id
    assert record["title"] == "Dune"
    assert record["authors"] == "Frank Herbert"
    assert record["isbn13"] == "9780441013593"
    assert list_copies(str(db_path))[0]["location"] == "Shelf A"


def test_multiple_copies_reuse_work_and_edition(db_path):
    first_work_id, first_copy_id = add_copy(str(db_path), sample_record())
    second_work_id, second_copy_id = add_copy(str(db_path), sample_record(), condition="new")
    assert first_work_id == second_work_id
    assert first_copy_id != second_copy_id
    assert len(list_copies(str(db_path))) == 2


def test_edit_and_remove_copy(db_path):
    _, copy_id = add_copy(str(db_path), sample_record())
    assert update_copy(str(db_path), copy_id, location="Study Shelf", condition="like_new")
    assert get_copy(str(db_path), copy_id)["location"] == "Study Shelf"
    assert remove_copy(str(db_path), copy_id)
    assert get_copy(str(db_path), copy_id) is None


def test_wishlist_round_trip(db_path):
    wishlist_id = add_wishlist(str(db_path), sample_record(), priority=1, notes="Find hardcover")
    rows = list_wishlist(str(db_path))
    assert rows[0]["id"] == wishlist_id
    assert rows[0]["priority"] == 1
    assert rows[0]["title"] == "Dune"
    assert remove_wishlist(str(db_path), wishlist_id)
    assert list_wishlist(str(db_path)) == []


def test_local_author_and_location_filters(db_path):
    add_copy(str(db_path), sample_record(), location="Study")
    assert len(list_copies(str(db_path), author="Herbert")) == 1
    assert len(list_copies(str(db_path), location="Study")) == 1
    assert list_copies(str(db_path), location="Kitchen") == []


def test_list_works_includes_works_without_physical_copies(db_path):
    owned_work_id, _ = add_copy(str(db_path), sample_record())
    with database(db_path) as connection:
        cursor = connection.execute(
            """INSERT INTO works(title, first_published_year, reading_status)
               VALUES (?, ?, ?)""",
            ("The Left Hand of Darkness", 1969, "read"),
        )
        unowned_work_id = int(cursor.lastrowid)
        connection.execute(
            "INSERT INTO authors(name) VALUES (?)", ("Ursula K. Le Guin",)
        )
        author_id = int(
            connection.execute(
                "SELECT id FROM authors WHERE name=?", ("Ursula K. Le Guin",)
            ).fetchone()["id"]
        )
        connection.execute(
            "INSERT INTO work_authors(work_id, author_id) VALUES (?, ?)",
            (unowned_work_id, author_id),
        )
        connection.execute(
            "INSERT INTO editions(work_id, isbn13) VALUES (?, ?)",
            (unowned_work_id, "9780143111597"),
        )

    rows = list_works(str(db_path))
    by_id = {row["work_id"]: row for row in rows}

    assert set(by_id) == {owned_work_id, unowned_work_id}
    assert by_id[owned_work_id]["copies"] == 1
    assert by_id[unowned_work_id]["copies"] == 0
    assert by_id[unowned_work_id]["editions"] == 1
    assert by_id[unowned_work_id]["authors"] == "Ursula K. Le Guin"
    assert by_id[unowned_work_id]["reading_status"] == "read"
    assert list_works(str(db_path), author="Le Guin")[0]["work_id"] == unowned_work_id
