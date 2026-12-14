from bookcase_cli.database import database
from bookcase_cli.repository import add_copy
from bookcase_cli.transfer import export_csv, export_json, import_csv, import_json


def sample_record():
    return {
        "shelf_id":8123,"title":"Transfer Book","subtitle":None,
        "description":"Export and import test.","first_published_year":2022,
        "language":"en","cover_url":None,"source_url":None,
        "authors":[{"id":66,"name":"Transfer Author"}],
        "genres":[{"name":"History","slug":"history"}],
        "editions":[],"matching_edition":None,"metadata_json":None,
    }


def test_json_export_import_restores_normalized_tables(db_path,tmp_path):
    add_copy(str(db_path),sample_record(),location="A1")
    with database(str(db_path)) as con:
        con.execute("UPDATE works SET reading_status='read'")
        con.execute(
            "INSERT INTO loans(direction,title,counterparty,started_on) VALUES ('borrowed',?,?,?)",
            ("Borrowed title","A friend","2026-01-01"),
        )
    output=export_json(str(db_path),tmp_path/"library.json")
    restored=tmp_path/"restored.sqlite3"
    assert import_json(str(restored),output) > 0
    with database(str(restored)) as con:
        assert tuple(con.execute("SELECT title,reading_status FROM works").fetchone()) == (
            "Transfer Book","read"
        )
        assert con.execute("SELECT location FROM copies").fetchone()[0] == "A1"
        assert con.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 1


def test_json_restore_refuses_nonempty_database(db_path,tmp_path):
    add_copy(str(db_path),sample_record())
    output=export_json(str(db_path),tmp_path/"library.json")
    try:
        import_json(str(db_path),output)
    except ValueError as exc:
        assert "empty database" in str(exc)
    else:
        raise AssertionError("Expected non-empty restore to be rejected")


def test_csv_round_trip_adds_copies(db_path,tmp_path):
    add_copy(str(db_path),sample_record(),location="Desk")
    output=export_csv(str(db_path),tmp_path/"library.csv")
    restored=tmp_path/"csv.sqlite3"
    assert import_csv(str(restored),output) == 1
    with database(str(restored)) as con:
        assert con.execute("SELECT title FROM works").fetchone()[0] == "Transfer Book"
        assert con.execute("SELECT location FROM copies").fetchone()[0] == "Desk"



def test_csv_import_restores_unread_status_when_merging(db_path,tmp_path):
    source_db=str(tmp_path/"source.sqlite3")
    add_copy(source_db,sample_record())
    csv_file=export_csv(source_db,tmp_path/"unread.csv")

    add_copy(str(db_path),sample_record())
    with database(str(db_path)) as con:
        con.execute("UPDATE works SET reading_status='read'")
    import_csv(str(db_path),csv_file)
    with database(str(db_path)) as con:
        assert con.execute("SELECT reading_status FROM works").fetchone()[0] == "unread"
