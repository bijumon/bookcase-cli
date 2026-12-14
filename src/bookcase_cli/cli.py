"""Command-line interface for Bookcase."""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from bookcase_cli import __version__
from bookcase_cli.catalogue import CatalogueError, lookup_isbn, search_books
from bookcase_cli.database import default_database_path, initialize
from bookcase_cli.repository import (
    add_copy,
    add_wishlist,
    get_copy,
    list_copies,
    list_wishlist,
    remove_copy,
    remove_wishlist,
    update_copy,
)

CONDITIONS = ("new", "like_new", "good", "fair", "poor", "unknown")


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

    commands.add_parser("init", help="create the database and schema")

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
    listing.add_argument("--author")
    listing.add_argument("--location")
    listing.add_argument("--json", action="store_true")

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
        rows.append([item.get("shelf_id"), item.get("title"), names, item.get("first_published_year")])
    _print_table(["Shelf ID", "Title", "Author(s)", "Year"], rows)
    if not rows:
        print("No results found.")


def _show_record(record: dict[str, Any], as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(record, ensure_ascii=False, indent=2, default=str))
        return
    print(f"Copy #{record['id']}: {record['title']}")
    print(f"Author(s): {record.get('authors') or 'Unknown'}")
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


def _valid_date(value: str | None) -> str | None:
    if value is None:
        return None
    from datetime import date
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError("Date must use YYYY-MM-DD format.") from exc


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
        rows = list_copies(db, author=args.author, location=args.location)
        if args.json:
            print(json.dumps([dict(row) for row in rows], ensure_ascii=False, indent=2))
        else:
            _print_table(
                ["Copy", "Title", "Author(s)", "Year", "ISBN-13", "Condition", "Location"],
                [[row["copy_id"], row["title"], row["authors"], row["first_published_year"],
                  row["isbn13"], row["condition"], row["location"]] for row in rows],
            )
            print(f"{len(rows)} copy/copies.")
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
            print(f"Removed wishlist entry #{wishlist_id}.")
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
        print("\n\nInterrupted.", file=sys.stderr)
        raise SystemExit(130) from None


if __name__ == "__main__":  # pragma: no cover
    main()
