from types import SimpleNamespace

from bookcase_cli.catalogue import normalize_book


def test_normalize_book_handles_work_and_isbn_fallback():
    author = SimpleNamespace(id=17, name="Ursula K. Le Guin")
    edition = SimpleNamespace(
        isbn10=None, isbn13="9780441013593", isbns=[], publisher="Ace", year=2005,
        language="en", pages=896, formats=["Paperback"],
    )
    work = SimpleNamespace(
        id=991, title="The Dispossessed", subtitle=None, year=1974, language="en",
        description=SimpleNamespace(text="A novel."), authors=[author], cover=True,
        editions=[edition],
    )

    record = normalize_book(work, requested_isbn="9780441013593", work=work)

    assert record["shelf_id"] == 991
    assert record["title"] == "The Dispossessed"
    assert record["authors"] == [{"id": 17, "name": "Ursula K. Le Guin"}]
    assert record["matching_edition"]["isbn13"] == "9780441013593"
    assert record["cover_url"].endswith("/991/en/640.avif")


def test_normalize_book_adds_requested_isbn_when_no_editions():
    book = SimpleNamespace(id=12, title="A Book", authors=[], year=2001, language="en", cover=False)
    record = normalize_book(book, requested_isbn="0306406152")
    assert record["editions"][0]["isbn10"] == "0306406152"
    assert record["matching_edition"] is record["editions"][0]
