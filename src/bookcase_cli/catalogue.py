"""Adapter around the Shelf ``bookinfo`` Python package.

The rest of Bookcase deliberately does not depend on Bookinfo's dataclass layout.
This module converts API objects into plain dictionaries suitable for persistence.
"""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any


class CatalogueError(RuntimeError):
    """A user-facing catalogue lookup failure."""


def _get(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(obj, dict) and name in obj:
            value = obj[name]
        else:
            value = getattr(obj, name, None)
        if value is not None:
            return value
    return default


def _plain(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if hasattr(value, "__dict__"):
        return {key: _plain(item) for key, item in vars(value).items() if not key.startswith("_")}
    return str(value)


def _description(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return _get(value, "text", "value", default=str(value))


def _isbn_digits(value: Any) -> str | None:
    if not value:
        return None
    normalized = "".join(char for char in str(value) if char.isdigit() or char.upper() == "X")
    return normalized or None


def normalize_book(book: Any, requested_isbn: str | None = None, work: Any = None) -> dict[str, Any]:
    """Normalize a Bookinfo Book or Work model to Bookcase's internal shape."""
    source = work if work is not None else book
    shelf_id = _get(source, "id", default=_get(book, "id"))
    title = _get(source, "title", default=_get(book, "title", default="Untitled"))
    authors = _get(source, "authors", default=_get(book, "authors", default=[])) or []
    author_items = []
    for author in authors:
        name = _get(author, "name", default=str(author))
        if name:
            author_items.append({"id": _get(author, "id"), "name": str(name)})

    year = _get(source, "year", "first_published", "first_published_year", default=_get(book, "year"))
    description = _description(_get(source, "description", default=_get(book, "description")))
    raw_genres = (
        _get(source, "tags") or _get(source, "genres") or _get(source, "subjects") or []
    )
    if isinstance(raw_genres, str):
        raw_genres = [raw_genres]
    genres: list[dict[str, str | None]] = []
    seen_genres: set[str] = set()
    for item in raw_genres:
        if isinstance(item, str):
            name, slug = item.strip(), None
        else:
            slug_value = _get(item, "slug")
            slug = str(slug_value).strip() if slug_value else None
            name_value = _get(item, "label", "name", "title", default=slug)
            name = str(name_value).strip() if name_value else ""
        key = (slug or name).casefold()
        if name and key not in seen_genres:
            genres.append({"name": name, "slug": slug})
            seen_genres.add(key)
    language = _get(source, "language", default=_get(book, "language"))
    cover = _get(source, "cover_url", "cover", default=_get(book, "cover_url", "cover"))
    source_url = f"https://shlf.bid/b/{shelf_id}/{language or 'en'}" if shelf_id else None
    if isinstance(cover, str) and cover.startswith(("https://", "http://")):
        cover_url = cover
    elif cover and shelf_id:
        cover_url = f"https://shlf.bid/b/{shelf_id}/{language or 'en'}/640.avif"
    else:
        cover_url = None

    editions_source = _get(source, "editions", default=[]) or []
    editions: list[dict[str, Any]] = []
    for edition in editions_source:
        isbns = _get(edition, "isbns", default=[]) or []
        isbn10 = _get(edition, "isbn10")
        isbn13 = _get(edition, "isbn13")
        single_isbn = _get(edition, "isbn")
        if single_isbn:
            digits = _isbn_digits(single_isbn)
            if digits and len(digits) == 10 and not isbn10:
                isbn10 = digits
            elif digits and len(digits) == 13 and not isbn13:
                isbn13 = digits
        for isbn in isbns:
            digits = _isbn_digits(isbn)
            if digits and len(digits) == 10 and not isbn10:
                isbn10 = digits
            elif digits and len(digits) == 13 and not isbn13:
                isbn13 = digits
        formats = _get(edition, "formats", "format", default=[])
        if isinstance(formats, (list, tuple)):
            formats = ", ".join(str(item) for item in formats if item) or None
        editions.append(
            {
                "isbn10": _isbn_digits(isbn10),
                "isbn13": _isbn_digits(isbn13),
                "publisher": _get(edition, "publisher"),
                "publication_year": _get(edition, "year", "publication_year"),
                "language": _get(edition, "language", default=language),
                "page_count": _get(edition, "pages", "page_count"),
                "format": formats,
                "cover_url": _get(edition, "cover_url"),
                "metadata_json": _plain(edition),
            }
        )

    normalized_requested = _isbn_digits(requested_isbn)
    matching = None
    if normalized_requested:
        matching = next(
            (
                item
                for item in editions
                if normalized_requested in {item.get("isbn10"), item.get("isbn13")}
            ),
            None,
        )
        if not matching:
            matching = {
                "isbn10": normalized_requested if len(normalized_requested) == 10 else None,
                "isbn13": normalized_requested if len(normalized_requested) == 13 else None,
                "publisher": None,
                "publication_year": year,
                "language": language,
                "page_count": None,
                "format": None,
                "cover_url": None,
                "metadata_json": None,
            }
            editions.insert(0, matching)

    return {
        "shelf_id": int(shelf_id) if shelf_id is not None else None,
        "title": str(title),
        "subtitle": _get(source, "subtitle", default=_get(book, "subtitle")),
        "description": description,
        "first_published_year": year if isinstance(year, int) else None,
        "language": language,
        "cover_url": cover_url,
        "source_url": source_url,
        "authors": author_items,
        "genres": genres,
        "editions": editions,
        "matching_edition": matching,
        "metadata_json": _plain(source),
    }


def _client():
    try:
        import bookinfo
    except ImportError as exc:  # pragma: no cover - exercised by packaging/install
        raise CatalogueError(
            "The 'bookinfo' package is not installed. Run `uv sync` to install dependencies."
        ) from exc
    return bookinfo


def search_books(query: str, limit: int = 10, language: str | None = None) -> list[dict[str, Any]]:
    api = _client()
    try:
        results = api.search(query, limit=limit, language=language)
        return [normalize_book(item) for item in results]
    except Exception as exc:  # Bookinfo exposes several API-specific exception classes.
        raise CatalogueError(f"Shelf search failed: {exc}") from exc


def lookup_isbn(isbn: str) -> dict[str, Any]:
    api = _client()
    try:
        book = api.isbn(isbn)
        work = api.work(book.id)
        return normalize_book(book, requested_isbn=isbn, work=work)
    except Exception as exc:
        if exc.__class__.__name__ == "NotFoundError":
            raise CatalogueError(f"No catalogue record found for ISBN {isbn}.") from exc
        raise CatalogueError(f"ISBN lookup failed: {exc}") from exc


def lookup_work(shelf_id: int) -> dict[str, Any]:
    api = _client()
    try:
        work = api.work(shelf_id)
        return normalize_book(work, work=work)
    except Exception as exc:
        raise CatalogueError(f"Could not retrieve Shelf work {shelf_id}: {exc}") from exc
