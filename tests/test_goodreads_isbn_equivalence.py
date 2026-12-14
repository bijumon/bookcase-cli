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
