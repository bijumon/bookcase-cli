from email.message import Message

import pytest

from bookcase_cli.covers import cache_cover, clear_cached_covers, list_cached_covers
from bookcase_cli.repository import add_copy


def test_cover_cache_download_and_clear(db_path,tmp_path,monkeypatch):
    record={
        "shelf_id":4481,"title":"Cached Cover","subtitle":None,"description":None,
        "first_published_year":2020,"language":"en",
        "cover_url":"https://covers.example/cover.png","source_url":None,
        "authors":[],"genres":[],"editions":[],"matching_edition":None,"metadata_json":None,
    }
    _,copy_id=add_copy(str(db_path),record)
    headers=Message()
    headers["Content-Type"]="image/png"
    headers["Content-Length"]="4"

    class Response:
        def __enter__(self): return self
        def __exit__(self,*args): return False
        def read(self,size=-1): return b"PNG!"

    Response.headers=headers

    class Opener:
        def open(self,request,timeout):
            assert request.full_url == record["cover_url"]
            assert timeout == 20
            return Response()

    monkeypatch.setattr("bookcase_cli.covers.build_opener",lambda *args: Opener())
    result=cache_cover(str(db_path),copy_id,cache_dir=tmp_path)
    assert result["size_bytes"] == 4
    assert (tmp_path / result["path"].split("/")[-1]).read_bytes() == b"PNG!"
    assert len(list_cached_covers(str(db_path))) == 1
    assert clear_cached_covers(str(db_path),copy_id,cache_dir=tmp_path) == 1
    assert list_cached_covers(str(db_path)) == []


def test_cover_cache_rejects_private_url(db_path,tmp_path):
    record={
        "shelf_id":4482,"title":"Private Cover","subtitle":None,"description":None,
        "first_published_year":2020,"language":"en","cover_url":"https://127.0.0.1/x.png",
        "source_url":None,"authors":[],"genres":[],"editions":[],
        "matching_edition":None,"metadata_json":None,
    }
    _,copy_id=add_copy(str(db_path),record)
    with pytest.raises(ValueError,match="Private or reserved"):
        cache_cover(str(db_path),copy_id,cache_dir=tmp_path)
