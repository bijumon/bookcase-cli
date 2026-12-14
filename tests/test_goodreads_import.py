import csv

from bookcase_cli.database import database
from bookcase_cli.goodreads import apply_goodreads, preview_goodreads



FIELDS = [
    "Book Id", "Title", "Author", "Author l-f", "Additional Authors", "ISBN", "ISBN13",
    "My Rating", "Publisher", "Binding", "Number of Pages", "Year Published",
    "Original Publication Year", "Date Read", "Date Added", "Bookshelves",
    "Bookshelves with positions", "Exclusive Shelf", "My Review", "Spoiler",
    "Private Notes", "Read Count", "Owned Copies",
]


def write_export(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def row(**overrides):
    result = {field: "" for field in FIELDS}
    result.update({
        "Book Id": "22328", "Title": "Neuromancer", "Author": "William Gibson",
        "ISBN": '=""', "ISBN13": '=""', "My Rating": "4.0",
        "Year Published": "1985", "Original Publication Year": "1984",
        "Date Added": "2011/03/07", "Exclusive Shelf": "read",
        "Date Read": "2011/03/08", "Bookshelves": "own, science-fiction",
        "Bookshelves with positions": "own (#1), science-fiction (#2)",
        "Private Notes": "Keep this private",
    })
    result.update(overrides)
    return result


def test_goodreads_preview_and_apply_are_repeatable(db_path, tmp_path):
    path = tmp_path / "goodreads.csv"
    write_export(path, [row()])
    preview = preview_goodreads(db_path, path)
    assert preview["counts"]["new"] == 1
    with database(db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM works").fetchone()[0] == 0

    result = apply_goodreads(db_path, path)
    assert result["new"] == 1
    with database(db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM works").fetchone()[0] == 1
        assert con.execute("SELECT COUNT(*) FROM copies").fetchone()[0] == 0
        work = con.execute("SELECT reading_status, metadata_json FROM works").fetchone()
        assert work["reading_status"] == "read"
        assert "Keep this private" in work["metadata_json"]
        assert con.execute("SELECT external_id FROM external_ids").fetchone()[0] == "22328"
        assert con.execute("SELECT rating FROM reading_log").fetchone()[0] == 4

    again = apply_goodreads(db_path, path)
    assert again["matched"] == 1
    with database(db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM works").fetchone()[0] == 1
        assert con.execute("SELECT COUNT(*) FROM reading_log").fetchone()[0] == 1


def test_goodreads_matches_existing_edition_by_isbn(db_path, tmp_path):
    path = tmp_path / "goodreads.csv"
    write_export(path, [row(**{"Book Id": "999", "ISBN13": '="9780441569595"'})])
    with database(db_path) as con:
        cur = con.execute("INSERT INTO works(title) VALUES('Neuromancer')")
        work_id = cur.lastrowid
        con.execute("INSERT INTO editions(work_id,isbn13) VALUES(?,?)", (work_id, "9780441569595"))
    preview = preview_goodreads(db_path, path)
    assert preview["counts"]["matched"] == 1
    apply_goodreads(db_path, path)
    with database(db_path) as con:
        assert con.execute("SELECT COUNT(*) FROM works").fetchone()[0] == 1
        assert con.execute("SELECT work_id FROM external_ids").fetchone()[0] == work_id


def test_goodreads_duplicate_ids_and_isbns_are_reported(db_path, tmp_path):
    path = tmp_path / "duplicates.csv"
    write_export(path, [row(), row(**{"Book Id": "22328", "Title": "Neuromancer (duplicate)"})])
    report = preview_goodreads(db_path, path)
    assert report["counts"]["conflict"] == 1
    assert report["counts"]["duplicate_csv"] == 1


def test_goodreads_title_author_candidate_is_not_auto_merged(db_path, tmp_path):
    path = tmp_path / "candidate.csv"
    write_export(path, [row(**{"Book Id": "777", "ISBN13": "", "ISBN": ""})])
    with database(db_path) as con:
        cur = con.execute("INSERT INTO works(title) VALUES('Neuromancer')")
        con.execute("INSERT INTO authors(name) VALUES('William Gibson')")
        author_id = con.execute("SELECT id FROM authors").fetchone()[0]
        con.execute("INSERT INTO work_authors(work_id,author_id) VALUES(?,?)", (cur.lastrowid, author_id))
    report = preview_goodreads(db_path, path)
    assert report["counts"]["possible_duplicate"] == 1


def test_goodreads_matches_isbn10_to_isbn13_equivalent(db_path, tmp_path):
    path = tmp_path / "isbn-equivalent.csv"
    write_export(path, [row(**{"Book Id": "1001", "ISBN": "", "ISBN13": '="9780441569595"'})])
    with database(db_path) as con:
        cur = con.execute("INSERT INTO works(title) VALUES('Neuromancer')")
        work_id = cur.lastrowid
        con.execute("INSERT INTO editions(work_id,isbn10) VALUES(?,?)", (work_id, "0441569595"))
    assert preview_goodreads(db_path, path)["counts"]["matched"] == 1
    apply_goodreads(db_path, path)
    with database(db_path) as con:
        editions = con.execute("SELECT COUNT(*) FROM editions WHERE work_id=?", (work_id,)).fetchone()[0]
        isbn13 = con.execute("SELECT isbn13 FROM editions WHERE work_id=?", (work_id,)).fetchone()[0]
        assert editions == 1
        assert isbn13 == "9780441569595"
