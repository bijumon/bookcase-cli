import json

import pytest

from bookcase_cli.cli import _dispatch, _format_price, build_parser
from bookcase_cli.database import database


def test_parser_accepts_global_database_option_before_command(tmp_path):
    args = build_parser().parse_args(["--db", str(tmp_path / "x.db"), "list"])
    assert args.command == "list"


def test_works_list_command_shows_unowned_catalogue_records(db_path, capsys):
    with database(db_path) as connection:
        connection.execute(
            "INSERT INTO works(title, first_published_year) VALUES (?, ?)",
            ("The Left Hand of Darkness", 1969),
        )

    args = build_parser().parse_args(
        ["--db", str(db_path), "works", "list"]
    )
    assert _dispatch(args) == 0
    output = capsys.readouterr().out
    assert "The Left Hand of Darkness" in output
    assert "0 work(s)." not in output
    assert "1 work(s)." in output


def test_works_list_command_supports_json(db_path, capsys):
    with database(db_path) as connection:
        connection.execute(
            "INSERT INTO works(title) VALUES (?)", ("A Wizard of Earthsea",)
        )

    args = build_parser().parse_args(
        ["--db", str(db_path), "works", "list", "--json"]
    )
    assert _dispatch(args) == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 1
    assert rows[0]["title"] == "A Wizard of Earthsea"
    assert rows[0]["copies"] == 0


def test_price_conversion():
    assert _format_price("499.50", "inr") == (49950, "INR")


@pytest.mark.parametrize("value", ["-1", "1.234", "not-a-price"])
def test_rejects_invalid_price(value):
    with pytest.raises(ValueError):
        _format_price(value, "INR")


def test_v04_commands_are_registered():
    parser = build_parser()
    scan = parser.parse_args(["scan", "9780441013593"])
    assert scan.command == "scan"
    export = parser.parse_args(["export", "library.json"])
    assert export.command == "export"
    loans = parser.parse_args(["loan", "list", "--all"])
    assert loans.command == "loan"
    assert loans.loan_command == "list"
    covers = parser.parse_args(["cover", "clear"])
    assert covers.command == "cover"
    assert covers.cover_command == "clear"



def test_loan_list_dispatch_does_not_require_date_options(db_path,capsys):
    args=build_parser().parse_args(["--db",str(db_path),"loan","list"])
    assert _dispatch(args) == 0
    assert "ID" in capsys.readouterr().out
