"""Command-line interface for Bookcase."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from bookcase_cli import __version__
from bookcase_cli.barcode import normalize_isbn_barcode
from bookcase_cli.catalogue import CatalogueError, lookup_isbn, search_books
from bookcase_cli.covers import cache_cover, clear_cached_covers, list_cached_covers
from bookcase_cli.database import default_database_path, initialize
from bookcase_cli.discovery import (
    add_to_series,
    author_bibliography,
    list_series,
    recommendations,
    remove_from_series,
    similar_books,
)
from bookcase_cli.goodreads import (
    apply_goodreads,
    preview_goodreads,
    resolve_goodreads_interactively,
)
from bookcase_cli.loans import borrow_book, lend_copy, list_loans, return_book
from bookcase_cli.local_search import search_local
from bookcase_cli.repository import (
    abandon_reading,
    add_copy,
    add_wishlist,
    add_work_genre,
    collection_stats,
    finish_reading,
    get_copy,
    list_copies,
    list_genres,
    list_reading_history,
    list_reading_status,
    list_wishlist,
    list_works,
    remove_copy,
    remove_wishlist,
    remove_work_genre,
    start_reading,
    update_copy,
    update_reading_review,
)
from bookcase_cli.transfer import export_collection, import_collection

CONDITIONS = ("new", "like_new", "good", "fair", "poor", "unknown")
READING_STATUSES = ("unread", "reading", "read", "abandoned")
SESSION_STATUSES = ("reading", "finished", "abandoned")


def _add_db_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--db", type=Path, default=Path(os.environ.get("BOOKCASE_DB", default_database_path())),
        help="SQLite database path (default: %(default)s)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bookcase", description="A local-first personal book collection manager."
    )
    parser.add_argument("--version", action="version", version=f"bookcase {__version__}")
    _add_db_argument(parser)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("init", help="create the database and apply migrations")

    search = commands.add_parser("search", help="search the online Shelf catalogue")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=10)
    search.add_argument("--language")
    search.add_argument("--json", action="store_true", help="print JSON")

    lookup = commands.add_parser("lookup", help="look up an ISBN in the online catalogue")
    lookup.add_argument("isbn")
    lookup.add_argument("--json", action="store_true")

    add = commands.add_parser("add", help="look up an ISBN and add a physical copy")
    add.add_argument("isbn")
    add.add_argument("--location")
    add.add_argument("--condition", choices=CONDITIONS, default="good")
    add.add_argument("--acquired-on", help="acquisition date (YYYY-MM-DD)")
    add.add_argument("--price", help="purchase price, e.g. 499.00")
    add.add_argument("--currency", default="INR", help="three-letter currency code (default: INR)")
    add.add_argument("--notes")

    listing = commands.add_parser("list", help="list locally owned copies (offline)")
    listing.add_argument("--author", help="filter by author name")
    listing.add_argument("--genre", help="filter by genre name or Shelf tag slug")
    listing.add_argument("--status", choices=READING_STATUSES, help="filter by reading status")
    listing.add_argument("--location")
    listing.add_argument("--json", action="store_true")

    works = commands.add_parser("works", help="browse bibliographic works")
    works_commands = works.add_subparsers(dest="works_command", required=True)
    works_list = works_commands.add_parser("list", help="list all works, including unowned works")
    works_list.add_argument("--author", help="filter by author name")
    works_list.add_argument("--genre", help="filter by genre name or Shelf tag slug")
    works_list.add_argument("--status", choices=READING_STATUSES, help="filter by reading status")
    works_list.add_argument("--json", action="store_true")

    show = commands.add_parser("show", help="show one owned copy (offline)")
    show.add_argument("copy_id", type=int)
    show.add_argument("--json", action="store_true")

    edit = commands.add_parser("edit", help="edit personal information for a copy")
    edit.add_argument("copy_id", type=int)
    edit.add_argument("--location")
    edit.add_argument("--condition", choices=CONDITIONS)
    edit.add_argument("--acquired-on")
    edit.add_argument("--price")
    edit.add_argument("--currency")
    edit.add_argument("--notes")

    remove = commands.add_parser("remove", help="remove an owned copy")
    remove.add_argument("copy_id", type=int)

    wishlist = commands.add_parser("wishlist", help="manage books you want to acquire")
    wishlist_commands = wishlist.add_subparsers(dest="wishlist_command", required=True)
    wish_add = wishlist_commands.add_parser("add", help="look up an ISBN and add it to the wishlist")
    wish_add.add_argument("isbn")
    wish_add.add_argument("--priority", type=int, choices=range(1, 6), default=3)
    wish_add.add_argument("--notes")
    wish_list = wishlist_commands.add_parser("list", help="list wishlist entries (offline)")
    wish_list.add_argument("--json", action="store_true")
    wish_remove = wishlist_commands.add_parser("remove", help="remove a wishlist entry")
    wish_remove.add_argument("wishlist_id", type=int)

    reading = commands.add_parser("reading", help="manage reading status, history, ratings and reviews")
    reading_commands = reading.add_subparsers(dest="reading_command", required=True)
    read_start = reading_commands.add_parser("start", help="start reading an owned copy")
    read_start.add_argument("copy_id", type=int)
    read_start.add_argument("--date", help="start date (YYYY-MM-DD; defaults to today)")

    read_finish = reading_commands.add_parser("finish", help="finish a reading session")
    read_finish.add_argument("reading_id", type=int)
    read_finish.add_argument("--date", help="finish date (YYYY-MM-DD; defaults to today)")
    read_finish.add_argument("--rating", type=int, choices=range(1, 6))
    read_finish.add_argument("--review", help="review text")

    read_abandon = reading_commands.add_parser("abandon", help="mark a reading session abandoned")
    read_abandon.add_argument("reading_id", type=int)
    read_abandon.add_argument("--date", help="date abandoned (YYYY-MM-DD; defaults to today)")
    read_abandon.add_argument("--review", help="optional note about abandoning the book")

    read_review = reading_commands.add_parser("review", help="add or update a session rating/review")
    read_review.add_argument("reading_id", type=int)
    read_review.add_argument("--rating", type=int, choices=range(1, 6))
    read_review.add_argument("--review")

    read_status = reading_commands.add_parser("status", help="show current reading status (offline)")
    read_status.add_argument("--status", choices=READING_STATUSES)
    read_status.add_argument("--author")
    read_status.add_argument("--genre")
    read_status.add_argument("--json", action="store_true")

    read_history = reading_commands.add_parser("history", help="show all reading sessions (offline)")
    read_history.add_argument("--status", choices=SESSION_STATUSES)
    read_history.add_argument("--author")
    read_history.add_argument("--genre")
    read_history.add_argument("--json", action="store_true")

    genre = commands.add_parser("genre", help="inspect and manage collection genres")
    genre_commands = genre.add_subparsers(dest="genre_command", required=True)
    genre_list = genre_commands.add_parser("list", help="list genres used in the collection")
    genre_list.add_argument("--json", action="store_true")
    genre_add = genre_commands.add_parser("add", help="assign a personal genre to a copy's work")
    genre_add.add_argument("copy_id", type=int)
    genre_add.add_argument("name")
    genre_remove = genre_commands.add_parser("remove", help="remove a genre from a copy's work")
    genre_remove.add_argument("copy_id", type=int)
    genre_remove.add_argument("name")

    series = commands.add_parser("series", help="manage locally curated book series")
    series_commands = series.add_subparsers(dest="series_command", required=True)
    sa = series_commands.add_parser("add", help="add a copy to a series")
    sa.add_argument("copy_id", type=int)
    sa.add_argument("name")
    sa.add_argument("--position", type=int)
    sr = series_commands.add_parser("remove", help="remove a copy from a series")
    sr.add_argument("copy_id", type=int)
    sr.add_argument("name")
    sl = series_commands.add_parser("list", help="list series or the works in one series")
    sl.add_argument("--name")
    sl.add_argument("--json", action="store_true")

    similar = commands.add_parser("similar", help="find books similar to an owned copy")
    similar.add_argument("copy_id", type=int)
    similar.add_argument("--limit", type=int, default=10)
    similar.add_argument("--json", action="store_true")
    bibliography = commands.add_parser("bibliography", help="search an author's bibliography")
    bibliography.add_argument("author")
    bibliography.add_argument("--limit", type=int, default=50)
    bibliography.add_argument("--json", action="store_true")
    recommend = commands.add_parser("recommend", help="recommend books based on your collection")
    recommend.add_argument("--limit", type=int, default=10)
    recommend.add_argument("--json", action="store_true")

    stats = commands.add_parser("stats", help="show collection and reading statistics")
    stats.add_argument("--year", type=int, help="year for completed-session count (defaults to current year)")
    stats.add_argument("--json", action="store_true")


    scan = commands.add_parser("scan", help="scan an ISBN barcode and add the matching copy")
    scan.add_argument("barcode", nargs="?", help="barcode value; omit to read from the scanner/stdin")
    scan.add_argument("--location")
    scan.add_argument("--condition", choices=CONDITIONS, default="good")
    scan.add_argument("--acquired-on")
    scan.add_argument("--price")
    scan.add_argument("--currency", default="INR")
    scan.add_argument("--notes")

    export_cmd = commands.add_parser("export", help="export collection data to CSV or JSON")
    export_cmd.add_argument("path", type=Path)
    export_cmd.add_argument("--format", choices=("auto","csv","json"), default="auto")
    import_cmd = commands.add_parser("import", help="import Bookcase CSV or JSON data")
    import_cmd.add_argument("path", type=Path)
    import_cmd.add_argument("--format", choices=("auto","csv","json"), default="auto")

    goodreads = commands.add_parser(
        "goodreads-import", help="preview or apply a Goodreads library CSV import"
    )
    goodreads.add_argument("path", type=Path)
    goodreads.add_argument(
        "--apply", action="store_true",
        help="apply the import; without this flag only show a dry-run preview",
    )
    goodreads.add_argument(
        "--interactive", action="store_true",
        help="resolve title/author candidates interactively (requires --apply)",
    )
    goodreads.add_argument(
        "--overwrite-policy",
        choices=("fill-empty", "replace-goodreads-metadata"),
        default="fill-empty",
        help="how to merge Goodreads source metadata (default: fill-empty)",
    )

    local = commands.add_parser("find", help="search the local collection using SQLite FTS5")
    local.add_argument("query")
    local.add_argument("--limit", type=int, default=25)
    local.add_argument("--json", action="store_true")

    loan = commands.add_parser("loan", help="manage lending and borrowing records")
    loan_commands = loan.add_subparsers(dest="loan_command", required=True)
    lend = loan_commands.add_parser("lend", help="lend an owned copy to someone")
    lend.add_argument("copy_id", type=int)
    lend.add_argument("counterparty")
    lend.add_argument("--date")
    lend.add_argument("--due-date")
    lend.add_argument("--notes")
    borrow = loan_commands.add_parser("borrow", help="record a book borrowed from someone")
    borrow.add_argument("title")
    borrow.add_argument("counterparty")
    borrow.add_argument("--author")
    borrow.add_argument("--date")
    borrow.add_argument("--due-date")
    borrow.add_argument("--notes")
    loan_return = loan_commands.add_parser("return", help="mark a loan as returned")
    loan_return.add_argument("loan_id", type=int)
    loan_return.add_argument("--date")
    loan_list = loan_commands.add_parser("list", help="list active or all loan records")
    loan_list.add_argument("--direction", choices=("lent","borrowed"))
    loan_list.add_argument("--all", action="store_true")
    loan_list.add_argument("--json", action="store_true")

    cover = commands.add_parser("cover", help="manage optional local cover-image caching")
    cover_commands = cover.add_subparsers(dest="cover_command", required=True)
    cover_cache = cover_commands.add_parser("cache", help="download one cover to the local cache")
    cover_cache.add_argument("copy_id", type=int)
    cover_cache.add_argument("--directory", type=Path)
    cover_cache.add_argument("--max-bytes", type=int, default=20 * 1024 * 1024)
    cover_list = cover_commands.add_parser("list", help="list cached covers")
    cover_list.add_argument("--json", action="store_true")
    cover_clear = cover_commands.add_parser("clear", help="remove cached cover files")
    cover_clear.add_argument("copy_id", nargs="?", type=int)
    cover_clear.add_argument("--directory", type=Path)

    return parser


def _format_price(value: str | None, currency: str) -> tuple[int | None, str | None]:
    if value is None:
        return None, None
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("Price must be a valid decimal amount, e.g. 499.00.") from exc
    if not amount.is_finite() or amount < 0 or amount.as_tuple().exponent < -2:
        raise ValueError("Price must be non-negative and have at most two decimal places.")
    if not re.fullmatch(r"[A-Za-z]{3}", currency):
        raise ValueError("Currency must be a three-letter ISO-style code, e.g. INR or USD.")
    return int(amount * 100), currency.upper()


def _print_table(headers: list[str], rows: list[list[Any]]) -> None:
    values = [[str(value if value is not None else "") for value in row] for row in rows]
    widths = [len(header) for header in headers]
    for row in values:
        for index, value in enumerate(row):
            widths[index] = min(max(widths[index], len(value)), 48)

    def line(row: list[str]) -> str:
        return "  ".join(value[:widths[i]].ljust(widths[i]) for i, value in enumerate(row))

    print(line(headers))
    print(line(["-" * width for width in widths]))
    for row in values:
        print(line(row))


def _print_book_results(results: list[dict[str, Any]], as_json: bool) -> None:
    if as_json:
        print(json.dumps(results, ensure_ascii=False, indent=2, default=str))
        return
    rows = []
    for item in results:
        names = ", ".join(author["name"] for author in item.get("authors", []))
        genres = ", ".join(genre["name"] for genre in item.get("genres", []))
        rows.append([item.get("shelf_id"), item.get("title"), names, item.get("first_published_year"), genres])
    _print_table(["Shelf ID", "Title", "Author(s)", "Year", "Genres"], rows)
    if not rows:
        print("No results found.")


def _show_record(record: dict[str, Any], as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(record, ensure_ascii=False, indent=2, default=str))
        return
    print(f"Copy #{record['id']}: {record['title']}")
    print(f"Author(s): {record.get('authors') or 'Unknown'}")
    print(f"Genres: {record.get('genres') or '—'}")
    print(f"Reading status: {record.get('reading_status') or 'unread'}")
    print(f"Average rating: {record.get('average_rating') if record.get('average_rating') is not None else '—'}")
    print(f"Year: {record.get('first_published_year') or 'Unknown'}")
    print(f"ISBN-10: {record.get('isbn10') or '—'}")
    print(f"ISBN-13: {record.get('isbn13') or '—'}")
    print(f"Publisher: {record.get('publisher') or 'Unknown'}")
    print(f"Edition year: {record.get('publication_year') or 'Unknown'}")
    print(f"Format: {record.get('format') or 'Unknown'}")
    print(f"Condition: {record.get('condition')}")
    print(f"Location: {record.get('location') or '—'}")
    print(f"Acquired: {record.get('acquired_on') or '—'}")
    print(f"Notes: {record.get('notes') or '—'}")
    print(f"Shelf: {record.get('source_url') or '—'}")
    if record.get("description"):
        print(f"\n{record['description']}")


def _valid_date(value: str | None, *, default_today: bool = False) -> str | None:
    if value is None:
        return date.today().isoformat() if default_today else None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError("Date must use YYYY-MM-DD format.") from exc


def _print_stats(stats: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return
    rows = [
        ["Owned copies", stats["owned_copies"]],
        ["Unique works", stats["unique_works"]],
        ["Authors", stats["authors"]],
        ["Genres", stats["genres"]],
        ["Wishlist entries", stats["wishlist_entries"]],
        ["Unread works", stats["unread_works"]],
        ["Currently reading", stats["currently_reading"]],
        ["Read works", stats["read_works"]],
        ["Abandoned works", stats["abandoned_works"]],
        ["Reading sessions", stats["reading_sessions"]],
        ["Finished sessions", stats["finished_sessions"]],
        [f"Finished in {stats['year']}", stats["finished_in_year"]],
        ["Abandoned sessions", stats["abandoned_sessions"]],
        ["Average rating", stats["average_rating"] if stats["average_rating"] is not None else "—"],
        ["Ratings recorded", stats["ratings_count"]],
    ]
    _print_table(["Statistic", "Value"], rows)
    print("Rating distribution: " + ", ".join(
        f"{rating}★ {count}" for rating, count in stats["rating_distribution"].items()
    ))


def _dispatch(args: argparse.Namespace) -> int:
    db = str(args.db)
    if args.command == "init":
        print(f"Initialized database: {initialize(db)}")
        return 0

    if args.command == "search":
        if args.limit < 1 or args.limit > 250:
            raise ValueError("--limit must be between 1 and 250.")
        _print_book_results(search_books(args.query, limit=args.limit, language=args.language), args.json)
        return 0

    if args.command == "lookup":
        record = lookup_isbn(args.isbn)
        if args.json:
            print(json.dumps(record, ensure_ascii=False, indent=2, default=str))
        else:
            _print_book_results([record], False)
            if record.get("description"):
                print(f"\n{record['description']}")
            for edition in record.get("editions", [])[:5]:
                print(
                    "Edition: "
                    f"{edition.get('isbn13') or edition.get('isbn10') or 'no ISBN'} | "
                    f"{edition.get('publisher') or 'unknown publisher'} | "
                    f"{edition.get('publication_year') or 'unknown year'} | "
                    f"{edition.get('format') or 'unknown format'}"
                )
        return 0

    if args.command == "add":
        record = lookup_isbn(args.isbn)
        price_minor, currency = _format_price(args.price, args.currency)
        _, copy_id = add_copy(
            db, record, condition=args.condition, location=args.location,
            acquired_on=_valid_date(args.acquired_on), purchase_price_minor=price_minor,
            purchase_currency=currency, notes=args.notes,
        )
        print(f"Added copy #{copy_id}: {record['title']}")
        return 0

    if args.command == "list":
        rows = list_copies(
            db, author=args.author, genre=args.genre, status=args.status, location=args.location
        )
        if args.json:
            print(json.dumps([dict(row) for row in rows], ensure_ascii=False, indent=2))
        else:
            _print_table(
                ["Copy", "Title", "Author(s)", "Genres", "Status", "Rating", "Year", "ISBN-13", "Condition", "Location"],
                [[row["copy_id"], row["title"], row["authors"], row["genres"], row["reading_status"],
                  row["average_rating"], row["first_published_year"], row["isbn13"], row["condition"], row["location"]]
                 for row in rows],
            )
            print(f"{len(rows)} copy/copies.")
        return 0

    if args.command == "works":
        if args.works_command == "list":
            rows = list_works(db, author=args.author, genre=args.genre, status=args.status)
            if args.json:
                print(json.dumps([dict(row) for row in rows], ensure_ascii=False, indent=2))
            else:
                _print_table(
                    ["Work", "Title", "Author(s)", "Genres", "Status", "Year",
                     "Editions", "Copies", "Sessions", "Rating"],
                    [[row["work_id"], row["title"], row["authors"], row["genres"],
                      row["reading_status"], row["first_published_year"], row["editions"],
                      row["copies"], row["sessions"], row["average_rating"]]
                     for row in rows],
                )
                print(f"{len(rows)} work(s).")
            return 0

    if args.command == "show":
        record = get_copy(db, args.copy_id)
        if not record:
            raise ValueError(f"Copy #{args.copy_id} was not found.")
        _show_record(record, args.json)
        return 0

    if args.command == "edit":
        changes: dict[str, Any] = {}
        if args.location is not None:
            changes["location"] = args.location
        if args.condition is not None:
            changes["condition"] = args.condition
        if args.acquired_on is not None:
            changes["acquired_on"] = _valid_date(args.acquired_on)
        if args.price is not None:
            price_minor, currency = _format_price(args.price, args.currency or "INR")
            changes["purchase_price_minor"] = price_minor
            changes["purchase_currency"] = currency
        elif args.currency is not None:
            if not re.fullmatch(r"[A-Za-z]{3}", args.currency):
                raise ValueError("Currency must be a three-letter code.")
            changes["purchase_currency"] = args.currency.upper()
        if args.notes is not None:
            changes["notes"] = args.notes
        if not changes:
            raise ValueError("Specify at least one field to update.")
        if not update_copy(db, args.copy_id, **changes):
            raise ValueError(f"Copy #{args.copy_id} was not found or nothing changed.")
        print(f"Updated copy #{args.copy_id}.")
        return 0

    if args.command == "remove":
        if not remove_copy(db, args.copy_id):
            raise ValueError(f"Copy #{args.copy_id} was not found.")
        print(f"Removed copy #{args.copy_id}.")
        return 0

    if args.command == "wishlist":
        if args.wishlist_command == "add":
            record = lookup_isbn(args.isbn)
            wishlist_id = add_wishlist(db, record, priority=args.priority, notes=args.notes)
            print(f"Added to wishlist #{wishlist_id}: {record['title']}")
            return 0
        if args.wishlist_command == "list":
            rows = list_wishlist(db)
            if args.json:
                print(json.dumps([dict(row) for row in rows], ensure_ascii=False, indent=2))
            else:
                _print_table(
                    ["ID", "Priority", "Title", "Author(s)", "Year", "ISBN-13", "Notes"],
                    [[row["id"], row["priority"], row["title"], row["authors"],
                      row["first_published_year"], row["isbn13"], row["notes"]] for row in rows],
                )
            return 0
        if args.wishlist_command == "remove":
            if not remove_wishlist(db, args.wishlist_id):
                raise ValueError(f"Wishlist entry #{args.wishlist_id} was not found.")
            print(f"Removed wishlist entry #{args.wishlist_id}.")
            return 0

    if args.command == "reading":
        if args.reading_command == "start":
            reading_id = start_reading(db, args.copy_id, _valid_date(args.date, default_today=True))
            print(f"Started reading session #{reading_id} for copy #{args.copy_id}.")
            return 0
        if args.reading_command == "finish":
            if not finish_reading(
                db, args.reading_id, _valid_date(args.date, default_today=True),
                rating=args.rating, review=args.review,
            ):
                raise ValueError(f"Active reading session #{args.reading_id} was not found.")
            print(f"Finished reading session #{args.reading_id}.")
            return 0
        if args.reading_command == "abandon":
            if not abandon_reading(
                db, args.reading_id, _valid_date(args.date, default_today=True), review=args.review
            ):
                raise ValueError(f"Active reading session #{args.reading_id} was not found.")
            print(f"Marked reading session #{args.reading_id} as abandoned.")
            return 0
        if args.reading_command == "review":
            if args.rating is None and args.review is None:
                raise ValueError("Specify --rating and/or --review.")
            if not update_reading_review(db, args.reading_id, rating=args.rating, review=args.review):
                raise ValueError(f"Reading session #{args.reading_id} was not found.")
            print(f"Updated review for reading session #{args.reading_id}.")
            return 0
        if args.reading_command == "status":
            rows = list_reading_status(db, status=args.status, author=args.author, genre=args.genre)
            if args.json:
                print(json.dumps([dict(row) for row in rows], ensure_ascii=False, indent=2))
            else:
                _print_table(
                    ["Work", "Title", "Author(s)", "Genres", "Status", "Copies", "Sessions", "Rating"],
                    [[row["work_id"], row["title"], row["authors"], row["genres"], row["reading_status"],
                      row["copies"], row["sessions"], row["average_rating"]] for row in rows],
                )
                print(f"{len(rows)} work(s).")
            return 0
        if args.reading_command == "history":
            rows = list_reading_history(db, status=args.status, author=args.author, genre=args.genre)
            if args.json:
                print(json.dumps([dict(row) for row in rows], ensure_ascii=False, indent=2))
            else:
                _print_table(
                    ["Session", "Title", "Author(s)", "Genres", "Status", "Started", "Finished", "Rating", "Review"],
                    [[row["reading_id"], row["title"], row["authors"], row["genres"], row["status"],
                      row["started_on"], row["finished_on"], row["rating"], row["review"]] for row in rows],
                )
                print(f"{len(rows)} reading session(s).")
            return 0

    if args.command == "genre":
        if args.genre_command == "list":
            rows = list_genres(db)
            if args.json:
                print(json.dumps([dict(row) for row in rows], ensure_ascii=False, indent=2))
            else:
                _print_table(
                    ["ID", "Genre", "Shelf slug", "Works", "Copies"],
                    [[row["id"], row["name"], row["slug"], row["work_count"], row["copy_count"]]
                     for row in rows],
                )
            return 0
        if args.genre_command == "add":
            if not add_work_genre(db, args.copy_id, args.name):
                raise ValueError(f"Copy #{args.copy_id} was not found.")
            print(f"Assigned genre {args.name!r} to the work for copy #{args.copy_id}.")
            return 0
        if args.genre_command == "remove":
            if not remove_work_genre(db, args.copy_id, args.name):
                raise ValueError(f"Copy #{args.copy_id} or genre {args.name!r} was not found.")
            print(f"Removed genre {args.name!r} from the work for copy #{args.copy_id}.")
            return 0

    if args.command == "series":
        if args.series_command == "add":
            if not add_to_series(db,args.copy_id,args.name,args.position):
                raise ValueError(f"Copy #{args.copy_id} was not found.")
            print(f"Added copy #{args.copy_id} to series {args.name!r}.")
            return 0
        if args.series_command == "remove":
            if not remove_from_series(db,args.copy_id,args.name):
                raise ValueError("Series membership was not found.")
            print(f"Removed copy #{args.copy_id} from series {args.name!r}.")
            return 0
        rows=list_series(db,args.name)
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        elif args.name:
            _print_table(["Title","Author(s)","Position"],[[r["title"],r["authors"],r["position"]] for r in rows])
        else:
            _print_table(["Series","Works"],[[r["name"],r["works"]] for r in rows])
        return 0
    if args.command in {"similar","bibliography","recommend"}:
        if not 1 <= args.limit <= 100:
            raise ValueError("--limit must be between 1 and 100.")
        if args.command == "similar":
            results = similar_books(db, args.copy_id, args.limit)
        elif args.command == "bibliography":
            results = author_bibliography(args.author, args.limit)
        else:
            results = recommendations(db, args.limit)
        _print_book_results(results,args.json)
        return 0


    if args.command == "scan":
        raw = args.barcode if args.barcode is not None else input("Scan ISBN barcode: ")
        isbn = normalize_isbn_barcode(raw)
        record = lookup_isbn(isbn)
        price_minor, currency = _format_price(args.price, args.currency)
        _, copy_id = add_copy(
            db,record,condition=args.condition,location=args.location,
            acquired_on=_valid_date(args.acquired_on),purchase_price_minor=price_minor,
            purchase_currency=currency,notes=args.notes,
        )
        print(f"Scanned {isbn}; added copy #{copy_id}: {record['title']}")
        return 0

    if args.command == "export":
        output=export_collection(db,args.path,args.format)
        print(f"Exported collection to {output}")
        return 0
    if args.command == "import":
        count=import_collection(db,args.path,args.format)
        print(f"Imported {count} record(s) from {args.path}")
        return 0
    if args.command == "goodreads-import":
        if args.interactive and not args.apply:
            raise ValueError("--interactive requires --apply.")
        if args.apply:
            resolutions = {}
            if args.interactive:
                preview = preview_goodreads(db, args.path)
                resolutions = resolve_goodreads_interactively(preview)
            report = apply_goodreads(
                db, args.path, resolutions=resolutions,
                overwrite_policy=args.overwrite_policy,
            )
        else:
            report = preview_goodreads(db, args.path)
        print(
            "Goodreads import "
            + ("applied" if args.apply else "preview (no changes made)")
        )
        print(f"Records: {report['records']}")
        for name, count in report["counts"].items():
            print(f"{name.replace('_', ' ').title()}: {count}")
        if args.apply:
            for item in report["actions"]:
                if item["applied_action"] == "skipped":
                    print(
                        f"  row {item['line']}: skipped — {item['title']} "
                        f"({item.get('reason', 'unresolved candidate')})"
                    )
            print(f"Reading events added: {report['reading_events_added']}")
            print(f"Candidate resolutions: {report['resolved']}")
        else:
            for item in report["actions"]:
                if item["action"] not in {"new", "matched"}:
                    print(
                        f"  row {item['line']}: {item['action']} — {item['title']}"
                    )
                    for candidate in item.get("candidates", []):
                        authors = ", ".join(candidate["authors"]) or "unknown author"
                        print(
                            f"    [{candidate['score']:.3f}] work #{candidate['work_id']}: "
                            f"{candidate['title']} — {authors}"
                        )
        return 0
    if args.command == "find":
        rows=search_local(db,args.query,limit=args.limit)
        if args.json:
            print(json.dumps(rows,ensure_ascii=False,indent=2))
        else:
            _print_table(
                ["Work","Title","Author(s)","Genres","Year","Status"],
                [[r["work_id"],r["title"],r["authors"],r["genres"],
                  r["first_published_year"],r["reading_status"]] for r in rows],
            )
            print(f"{len(rows)} result(s).")
        return 0

    if args.command == "loan":
        if args.loan_command in {"lend","borrow","return"}:
            today=_valid_date(args.date,default_today=True)
        else:
            today=None
        due=_valid_date(args.due_date) if args.loan_command in {"lend","borrow"} else None
        if due and today and due < today:
            raise ValueError("Due date cannot be earlier than the loan date.")
        if args.loan_command == "lend":
            loan_id=lend_copy(db,args.copy_id,args.counterparty,today,due_on=due,notes=args.notes)
            print(f"Recorded loan #{loan_id}: copy #{args.copy_id} lent to {args.counterparty}.")
            return 0
        if args.loan_command == "borrow":
            loan_id=borrow_book(db,args.title,args.counterparty,today,author=args.author,
                                due_on=due,notes=args.notes)
            print(f"Recorded borrowed book #{loan_id}: {args.title}.")
            return 0
        if args.loan_command == "return":
            if not return_book(db,args.loan_id,today):
                raise ValueError(f"Active loan #{args.loan_id} was not found.")
            print(f"Marked loan #{args.loan_id} returned.")
            return 0
        rows=list_loans(db,direction=args.direction,active_only=not args.all)
        if args.json:
            print(json.dumps([dict(r) for r in rows],ensure_ascii=False,indent=2))
        else:
            _print_table(
                ["ID","Type","Title","Person","Started","Due","Returned","Copy"],
                [[r["id"],r["direction"],r["title"],r["counterparty"],r["started_on"],
                  r["due_on"],r["returned_on"],r["copy_id"]] for r in rows],
            )
        return 0

    if args.command == "cover":
        if args.cover_command == "cache":
            result=cache_cover(db,args.copy_id,cache_dir=args.directory,max_bytes=args.max_bytes)
            print(f"Cached cover for {result['title']}: {result['path']}")
            return 0
        if args.cover_command == "list":
            rows=list_cached_covers(db)
            if args.json:
                print(json.dumps(rows,ensure_ascii=False,indent=2))
            else:
                _print_table(
                    ["Title","Path","Type","Bytes"],
                    [[r["title"],r["local_path"],r["content_type"],r["size_bytes"]] for r in rows],
                )
            return 0
        count=clear_cached_covers(db,args.copy_id,cache_dir=args.directory)
        print(f"Cleared {count} cached cover(s).")
        return 0

    if args.command == "stats":
        if args.year is not None and not 1 <= args.year <= 9998:
            raise ValueError("--year must be between 1 and 9998.")
        _print_stats(collection_stats(db, year=args.year), args.json)
        return 0

    raise AssertionError("Unhandled command")


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        raise SystemExit(_dispatch(args))
    except CatalogueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    except (ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        raise SystemExit(130) from None


if __name__ == "__main__":  # pragma: no cover
    main()
