"""Safe Goodreads CSV import planning and application.

Goodreads rows describe catalogue works/editions, not physical copies. This importer
therefore never creates rows in the copies table.
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from bookcase_cli.database import database

OVERWRITE_POLICIES = ("fill-empty", "replace-goodreads-metadata")


def _cell(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    match = re.fullmatch(r'="?([^"]*)"?', value)
    return (match.group(1) if match else value).strip() or None


def _isbn(value: str | None) -> str | None:
    value = _cell(value)
    if value is None:
        return None
    value = re.sub(r"[^0-9Xx]", "", value).upper()
    if not value:
        return None
    if len(value) not in (10, 13):
        raise ValueError(f"invalid ISBN length: {value!r}")
    return value


def _integer(value: str | None, field: str, minimum: int = 0) -> int | None:
    value = _cell(value)
    if value is None:
        return None
    try:
        number = int(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be an integer") from exc
    if number < minimum:
        raise ValueError(f"{field} must be at least {minimum}")
    return number


def _date(value: str | None, field: str) -> str | None:
    value = _cell(value)
    if value is None:
        return None
    for fmt in ("%Y/%m/%d", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f"{field} has unsupported date {value!r}")


def _rating(value: str | None) -> int | None:
    value = _cell(value)
    if value is None or value == "0":
        return None
    try:
        rating = float(value)
    except ValueError as exc:
        raise ValueError("My Rating must be between 0 and 5") from exc
    if not rating.is_integer() or not 1 <= rating <= 5:
        raise ValueError("My Rating must be a whole number from 0 to 5")
    return int(rating)


def _parse_row(row: dict[str, str], line: int) -> dict[str, Any]:
    try:
        book_id = _cell(row.get("Book Id"))
        title = _cell(row.get("Title"))
        author = _cell(row.get("Author"))
        author_sort = _cell(row.get("Author l-f"))
        if not book_id or not book_id.isdigit():
            raise ValueError("Book Id is required and must be numeric")
        if not title:
            raise ValueError("Title is required")
        isbn10 = _isbn(row.get("ISBN"))
        isbn13 = _isbn(row.get("ISBN13"))
        authors = [author] if author else []
        authors.extend(x.strip() for x in (row.get("Additional Authors") or "").split(",") if x.strip())
        shelves = [x.strip() for x in (row.get("Bookshelves") or "").split(",") if x.strip()]
        positions: dict[str, int] = {}
        for item in (row.get("Bookshelves with positions") or "").split(","):
            found = re.fullmatch(r"\s*(.*?)\s*\(#(\d+)\)\s*", item)
            if found:
                positions[found.group(1)] = int(found.group(2))
        exclusive = _cell(row.get("Exclusive Shelf"))
        status = {"read": "read", "currently-reading": "reading", "to-read": "unread"}.get(exclusive, "unread")
        spoiler = (_cell(row.get("Spoiler")) or "").casefold() in {"true", "yes", "1"}
        date_added = _date(row.get("Date Added"), "Date Added")
        private_notes = _cell(row.get("Private Notes"))
        read_count = _integer(row.get("Read Count"), "Read Count")
        owned_copies = _integer(row.get("Owned Copies"), "Owned Copies")
        metadata = {"goodreads": {
            "date_added": date_added, "author_sort": author_sort, "shelves": shelves, "shelf_positions": positions,
            "exclusive_shelf": exclusive, "spoiler": spoiler,
            "private_notes": private_notes, "read_count": read_count, "owned_copies": owned_copies,
            "rating": _rating(row.get("My Rating")), "review": _cell(row.get("My Review")),
        }}
        return {
            "line": line, "goodreads_id": book_id, "title": title, "authors": authors,
            "isbn10": isbn10, "isbn13": isbn13, "rating": _rating(row.get("My Rating")),
            "publisher": _cell(row.get("Publisher")), "format": _cell(row.get("Binding")),
            "page_count": _integer(row.get("Number of Pages"), "Number of Pages"),
            "publication_year": _integer(row.get("Year Published"), "Year Published", 1),
            "original_year": _integer(row.get("Original Publication Year"), "Original Publication Year", 1),
            "date_read": _date(row.get("Date Read"), "Date Read"), "date_added": date_added,
            "shelves": shelves, "shelf_positions": positions, "exclusive_shelf": exclusive,
            "status": status, "review": _cell(row.get("My Review")), "spoiler": spoiler,
            "private_notes": private_notes, "read_count": read_count, "owned_copies": owned_copies,
            "metadata": metadata,
        }
    except (ValueError, TypeError) as exc:
        raise ValueError(f"CSV row {line}: {exc}") from exc


def read_goodreads_csv(path: str | Path) -> list[dict[str, Any]]:
    source = Path(path).expanduser()
    try:
        with source.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            missing = sorted({"Book Id", "Title"} - set(reader.fieldnames or []))
            if missing:
                raise ValueError("Goodreads CSV is missing required columns: " + ", ".join(missing))
            return [_parse_row(row, line) for line, row in enumerate(reader, start=2)]
    except OSError as exc:
        raise ValueError(f"Could not read Goodreads CSV: {exc}") from exc


def _isbn13_from_10(value: str) -> str | None:
    if len(value) != 10:
        return None
    base = "978" + value[:9]
    check = (10 - sum(int(digit) * (1 if index % 2 == 0 else 3)
                      for index, digit in enumerate(base)) % 10) % 10
    return base + str(check)


def _isbn10_from_13(value: str) -> str | None:
    if len(value) != 13 or not value.startswith("978"):
        return None
    base = value[3:12]
    check = sum((10 - index) * int(digit) for index, digit in enumerate(base))
    digit = (11 - check % 11) % 11
    return base + ("X" if digit == 10 else str(digit))


def _normalise_match_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(re.sub(r"[^\w]+", " ", value).split())


def _title_author_candidates(
    connection: sqlite3.Connection, row: dict[str, Any], limit: int = 5
) -> list[dict[str, Any]]:
    title = _normalise_match_text(row["title"])
    authors = [_normalise_match_text(name) for name in row["authors"]]
    records = connection.execute(
        """SELECT w.id, w.title,
                  COALESCE(group_concat(a.name, char(31)), '') AS author_names
           FROM works w
           LEFT JOIN work_authors wa ON wa.work_id=w.id
           LEFT JOIN authors a ON a.id=wa.author_id
           GROUP BY w.id"""
    ).fetchall()
    matches = []
    for record in records:
        candidate_title = _normalise_match_text(record["title"])
        title_score = SequenceMatcher(None, title, candidate_title).ratio()
        candidate_authors = [
            _normalise_match_text(name)
            for name in record["author_names"].split(chr(31))
            if name
        ]
        author_score = 0.0
        if authors and candidate_authors:
            author_score = max(
                SequenceMatcher(None, left, right).ratio()
                for left in authors
                for right in candidate_authors
            )
        if title_score < 0.78:
            continue
        if authors and candidate_authors and author_score < 0.5 and title_score < 0.94:
            continue
        if authors and not candidate_authors and title_score < 0.94:
            continue
        if not authors and title_score < 0.94:
            continue
        matches.append({
            "work_id": int(record["id"]),
            "title": record["title"],
            "authors": candidate_authors,
            "score": round(title_score * 0.8 + author_score * 0.2, 3),
            "title_score": round(title_score, 3),
            "author_score": round(author_score, 3),
        })
    return sorted(matches, key=lambda item: (-item["score"], item["work_id"]))[:limit]


def _match(connection: sqlite3.Connection, row: dict[str, Any]) -> tuple[int | None, str | None]:
    external = connection.execute(
        "SELECT work_id FROM external_ids WHERE source='goodreads' AND external_id=?",
        (row["goodreads_id"],),
    ).fetchone()
    candidates: set[int] = set()
    lookups = [("isbn13", row["isbn13"]), ("isbn10", row["isbn10"])]
    if row["isbn10"]:
        lookups.append(("isbn13", _isbn13_from_10(row["isbn10"])))
    if row["isbn13"]:
        lookups.append(("isbn10", _isbn10_from_13(row["isbn13"])))
    for column, value in lookups:
        if value:
            candidates.update(int(r["work_id"]) for r in connection.execute(
                f"SELECT work_id FROM editions WHERE {column}=?", (value,)
            ))
    if external:
        external_work = int(external["work_id"])
        if candidates - {external_work}:
            return None, "conflict"
        return external_work, "goodreads_id"
    if len(candidates) == 1:
        return candidates.pop(), "isbn"
    if len(candidates) > 1:
        return None, "conflict"
    if _title_author_candidates(connection, row):
        return None, "possible_duplicate"
    return None, None

def preview_goodreads(db_path: str | Path, path: str | Path) -> dict[str, Any]:
    rows = read_goodreads_csv(path)
    by_id: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_isbn: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        by_id[row["goodreads_id"]].append(row)
        for key in ("isbn10", "isbn13"):
            if row[key]:
                canonical = _isbn13_from_10(row[key]) if key == "isbn10" else row[key]
                by_isbn[canonical or row[key]].add(row["goodreads_id"])
    duplicates = {key for key, group in by_id.items() if len(group) > 1}
    isbn_conflicts = {key for key, ids in by_isbn.items() if len(ids) > 1}
    actions = []
    with database(db_path) as con:
        seen: set[str] = set()
        for row in rows:
            if row["goodreads_id"] in seen:
                actions.append({
                    "line": row["line"], "title": row["title"],
                    "action": "duplicate_csv", "candidates": [],
                })
                continue
            seen.add(row["goodreads_id"])
            isbn_mismatch = bool(
                row["isbn10"] and row["isbn13"]
                and _isbn13_from_10(row["isbn10"]) != row["isbn13"]
            )
            canonical_isbns = [
                (_isbn13_from_10(row["isbn10"]) or row["isbn10"])
                if row["isbn10"] else None,
                row["isbn13"],
            ]
            if (
                row["goodreads_id"] in duplicates
                or isbn_mismatch
                or any(value in isbn_conflicts for value in canonical_isbns if value)
            ):
                action, reason, candidates = (
                    "conflict", "duplicate source ID or ISBN in CSV", []
                )
            else:
                work_id, reason = _match(con, row)
                candidates = (
                    _title_author_candidates(con, row)
                    if reason == "possible_duplicate" else []
                )
                if reason == "conflict":
                    action = "conflict"
                elif reason == "possible_duplicate":
                    action = "possible_duplicate"
                elif work_id is not None:
                    action = "matched"
                else:
                    action = "new"
            actions.append({
                "line": row["line"], "title": row["title"], "action": action,
                "reason": reason, "candidates": candidates,
            })
    counts = {
        name: sum(item["action"] == name for item in actions)
        for name in ("new", "matched", "duplicate_csv", "possible_duplicate", "conflict")
    }
    return {"records": len(rows), "counts": counts, "actions": actions}


def resolve_goodreads_interactively(
    report: dict[str, Any],
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], Any] = print,
) -> dict[int, int | str]:
    """Prompt for a candidate work, a new work, or a skip for each candidate row."""
    resolutions: dict[int, int | str] = {}
    for item in report["actions"]:
        if item["action"] != "possible_duplicate":
            continue
        output_fn(f"\nCSV row {item['line']}: {item['title']}")
        for index, candidate in enumerate(item["candidates"], start=1):
            author_text = ", ".join(candidate["authors"]) or "unknown author"
            output_fn(
                f"  {index}. [{candidate['score']:.3f}] "
                f"{candidate['title']} — {author_text} (work #{candidate['work_id']})"
            )
        output_fn("  n. Create a new work")
        output_fn("  s. Skip this row")
        while True:
            choice = input_fn("Select a candidate, n, or s: ").strip().casefold()
            if choice == "n":
                resolutions[item["line"]] = "new"
                break
            if choice == "s":
                resolutions[item["line"]] = "skip"
                break
            if choice.isdigit() and 1 <= int(choice) <= len(item["candidates"]):
                resolutions[item["line"]] = item["candidates"][int(choice) - 1]["work_id"]
                break
            output_fn("Invalid selection; enter a listed number, n, or s.")
    return resolutions

def apply_goodreads(db_path: str | Path, path: str | Path) -> dict[str, Any]:
    rows = read_goodreads_csv(path)
    preview = preview_goodreads(db_path, path)
    actions = {item["line"]: item for item in preview["actions"]}
    result = dict(preview["counts"])
    result["updated"] = 0
    with database(db_path) as con:
        for row in rows:
            action = actions[row["line"]]["action"]
            if action in {"duplicate_csv", "possible_duplicate", "conflict"}:
                continue
            work_id = None
            if action == "matched":
                work_id, _ = _match(con, row)
            if work_id is None:
                cur = con.execute(
                    """INSERT INTO works(title, first_published_year, reading_status, metadata_json)
                       VALUES (?, ?, ?, ?)""",
                    (row["title"], row["original_year"], row["status"],
                     json.dumps(row["metadata"], ensure_ascii=False)),
                )
                work_id = int(cur.lastrowid)
            else:
                existing = con.execute("SELECT * FROM works WHERE id=?", (work_id,)).fetchone()
                metadata = json.loads(existing["metadata_json"] or "{}")
                if not isinstance(metadata, dict):
                    metadata = {"source_metadata": metadata}
                goodreads_metadata = metadata.get("goodreads")
                if not isinstance(goodreads_metadata, dict):
                    goodreads_metadata = {}
                    metadata["goodreads"] = goodreads_metadata
                for key, value in row["metadata"]["goodreads"].items():
                    if goodreads_metadata.get(key) in (None, "", [], {}):
                        goodreads_metadata[key] = value
                con.execute(
                    """UPDATE works SET first_published_year=COALESCE(first_published_year, ?),
                       metadata_json=?, updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                    (row["original_year"], json.dumps(metadata, ensure_ascii=False), work_id),
                )
                result["updated"] += 1
            con.execute(
                "INSERT OR IGNORE INTO external_ids(source, external_id, work_id) VALUES('goodreads', ?, ?)",
                (row["goodreads_id"], work_id),
            )
            for position, name in enumerate(row["authors"]):
                con.execute("INSERT OR IGNORE INTO authors(name) VALUES(?)", (name,))
                author_id = int(con.execute("SELECT id FROM authors WHERE name=? COLLATE NOCASE", (name,)).fetchone()["id"])
                con.execute(
                    "INSERT OR IGNORE INTO work_authors(work_id, author_id, position, role) VALUES(?,?,?,?)",
                    (work_id, author_id, position, "author" if position == 0 else "contributor"),
                )
            if row["isbn10"] or row["isbn13"]:
                existing = None
                if row["isbn13"]:
                    existing = con.execute("SELECT id FROM editions WHERE isbn13=?", (row["isbn13"],)).fetchone()
                if existing is None and row["isbn10"]:
                    existing = con.execute("SELECT id FROM editions WHERE isbn10=?", (row["isbn10"],)).fetchone()
                if existing is None and row["isbn10"]:
                    equivalent = _isbn13_from_10(row["isbn10"])
                    if equivalent:
                        existing = con.execute("SELECT id FROM editions WHERE isbn13=?", (equivalent,)).fetchone()
                if existing is None and row["isbn13"]:
                    equivalent = _isbn10_from_13(row["isbn13"])
                    if equivalent:
                        existing = con.execute("SELECT id FROM editions WHERE isbn10=?", (equivalent,)).fetchone()
                if existing is None:
                    con.execute(
                        """INSERT INTO editions(work_id,isbn10,isbn13,publisher,publication_year,page_count,format)
                           VALUES(?,?,?,?,?,?,?)""",
                        (work_id,row["isbn10"],row["isbn13"],row["publisher"],row["publication_year"],
                         row["page_count"],row["format"]),
                    )
                else:
                    con.execute(
                        """UPDATE editions SET isbn10=COALESCE(isbn10,?),isbn13=COALESCE(isbn13,?),
                           publisher=COALESCE(publisher,?),publication_year=COALESCE(publication_year,?),
                           page_count=COALESCE(page_count,?),format=COALESCE(format,?)
                           WHERE id=? AND work_id=?""",
                        (row["isbn10"],row["isbn13"],row["publisher"],row["publication_year"],
                         row["page_count"],row["format"],existing["id"],work_id),
                    )
            current = con.execute("SELECT reading_status FROM works WHERE id=?", (work_id,)).fetchone()["reading_status"]
            incoming = {"read": "read", "currently-reading": "reading"}.get(row["exclusive_shelf"], "unread")
            if current == "unread" and incoming != "unread":
                con.execute("UPDATE works SET reading_status=? WHERE id=?", (incoming,work_id))
            if row["date_read"]:
                status = "finished"
                started = row["date_read"]
                finished = row["date_read"]
                exists = con.execute(
                    """SELECT id FROM reading_log WHERE work_id=? AND status=? AND
                       COALESCE(finished_on,'')=COALESCE(?,'') AND rating IS ? AND review IS ?""",
                    (work_id,status,finished,row["rating"],row["review"]),
                ).fetchone()
                if exists is None:
                    con.execute(
                        """INSERT INTO reading_log(work_id,status,started_on,finished_on,rating,review)
                           VALUES(?,?,?,?,?,?)""",
                        (work_id,status,started,finished,row["rating"],row["review"]),
                    )
    return result
