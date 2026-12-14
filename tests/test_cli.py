import pytest

from bookcase_cli.cli import _format_price, build_parser


def test_parser_accepts_global_database_option_before_command(tmp_path):
    args = build_parser().parse_args(["--db", str(tmp_path / "x.db"), "list"])
    assert args.command == "list"


def test_price_conversion():
    assert _format_price("499.50", "inr") == (49950, "INR")


@pytest.mark.parametrize("value", ["-1", "1.234", "not-a-price"])
def test_rejects_invalid_price(value):
    with pytest.raises(ValueError):
        _format_price(value, "INR")
