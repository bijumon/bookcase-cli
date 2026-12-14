"""ISBN decoding and validation for keyboard-wedge barcode scanners."""

from __future__ import annotations

import re


def normalize_isbn_barcode(value: str) -> str:
    """Return a validated ISBN-13 from an ISBN-10/Bookland EAN-13 barcode.

    USB scanners generally type the decoded EAN characters into the terminal. Common
    two- and five-digit EAN add-on codes are ignored after the ISBN barcode.
    """
    raw = value.strip()
    if raw.startswith("]E0"):
        raw = raw[3:]
    compact = re.sub(r"[\s-]", "", raw).upper()

    if len(compact) in (15, 18) and compact[:13].isdigit() and compact[13:].isdigit():
        compact = compact[:13]

    if len(compact) == 10 and re.fullmatch(r"[0-9]{9}[0-9X]", compact):
        total = sum((10 - index) * (10 if char == "X" else int(char))
                    for index, char in enumerate(compact))
        if total % 11:
            raise ValueError("The scanned ISBN-10 has an invalid check digit.")
        return _isbn10_to_13(compact)

    if len(compact) != 13 or not compact.isdigit():
        raise ValueError("Scan a 10-digit ISBN or a 13-digit ISBN/EAN-13 barcode.")
    if not compact.startswith(("978", "979")):
        raise ValueError("The EAN-13 barcode is not a Bookland ISBN barcode (978/979).")
    expected = (10 - sum(
        int(char) * (1 if index % 2 == 0 else 3)
        for index, char in enumerate(compact[:12])
    ) % 10) % 10
    if expected != int(compact[-1]):
        raise ValueError("The scanned ISBN-13 has an invalid check digit.")
    return compact


def _isbn10_to_13(isbn10: str) -> str:
    stem = "978" + isbn10[:9]
    check = (10 - sum(
        int(char) * (1 if index % 2 == 0 else 3)
        for index, char in enumerate(stem)
    ) % 10) % 10
    return stem + str(check)
