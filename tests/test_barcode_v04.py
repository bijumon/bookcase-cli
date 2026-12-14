import pytest

from bookcase_cli.barcode import normalize_isbn_barcode


def test_isbn13_barcode_validation():
    assert normalize_isbn_barcode("9780441013593") == "9780441013593"
    assert normalize_isbn_barcode("]E09780441013593") == "9780441013593"
    assert normalize_isbn_barcode("978044101359312") == "9780441013593"


def test_isbn10_converts_to_isbn13():
    assert normalize_isbn_barcode("0441013597") == "9780441013593"


@pytest.mark.parametrize("value", ["9780441013594","1234567890123","bad"])
def test_invalid_barcode_is_rejected(value):
    with pytest.raises(ValueError):
        normalize_isbn_barcode(value)
