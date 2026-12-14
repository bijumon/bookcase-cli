import pytest

from bookcase_cli.loans import borrow_book, lend_copy, list_loans, return_book
from bookcase_cli.repository import add_copy


def record():
    return {
        "shelf_id":8877,"title":"Loan Test","subtitle":None,"description":None,
        "first_published_year":2020,"language":"en","cover_url":None,"source_url":None,
        "authors":[{"id":8,"name":"Loan Author"}],"genres":[],"editions":[],
        "matching_edition":None,"metadata_json":None,
    }


def test_lending_and_borrowing_lifecycle(db_path):
    _,copy_id=add_copy(str(db_path),record())
    lent_id=lend_copy(str(db_path),copy_id,"Alex","2026-01-01",due_on="2026-01-14")
    borrowed_id=borrow_book(str(db_path),"Borrowed title","Morgan","2026-01-02",author="Another Author")
    assert len(list_loans(str(db_path),active_only=True)) == 2
    assert return_book(str(db_path),lent_id,"2026-01-10")
    assert return_book(str(db_path),borrowed_id,"2026-01-11")
    assert list_loans(str(db_path),active_only=True) == []


def test_same_copy_cannot_be_lent_twice(db_path):
    _,copy_id=add_copy(str(db_path),record())
    lend_copy(str(db_path),copy_id,"Alex","2026-01-01")
    with pytest.raises(ValueError,match="already on loan"):
        lend_copy(str(db_path),copy_id,"Morgan","2026-01-02")
