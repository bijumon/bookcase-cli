"""Optional local cover-image cache."""

from __future__ import annotations

import hashlib
import ipaddress
import mimetypes
import os
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from bookcase_cli.database import database


def default_cover_cache_dir() -> Path:
    root = os.environ.get("XDG_CACHE_HOME")
    base = Path(root).expanduser() if root else Path.home() / ".cache"
    return base / "bookcase" / "covers"


def _validate_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Cover caching only accepts public HTTPS image URLs.")
    host = parsed.hostname.casefold()
    if host in {"localhost","localhost.localdomain"} or host.endswith(".local"):
        raise ValueError("Local network addresses cannot be used for cover caching.")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return
    if not address.is_global:
        raise ValueError("Private or reserved IP addresses cannot be used for cover caching.")


def cache_cover(
    db_path: str, copy_id: int, *, cache_dir: str | Path | None = None,
    max_bytes: int = 20 * 1024 * 1024,
) -> dict:
    """Download and cache the cover for an owned copy."""
    if not 1 <= max_bytes <= 100 * 1024 * 1024:
        raise ValueError("Maximum cover size must be between 1 byte and 100 MiB.")
    with database(db_path) as con:
        row = con.execute(
            """SELECT w.id AS work_id,COALESCE(w.cover_url,e.cover_url) AS cover_url,w.title
               FROM copies c JOIN works w ON w.id=c.work_id
               LEFT JOIN editions e ON e.id=c.edition_id WHERE c.id=?""",(copy_id,)
        ).fetchone()
    if row is None:
        raise ValueError(f"Copy #{copy_id} was not found.")
    url = row["cover_url"]
    if not url:
        raise ValueError("No cover-image URL is available for this copy.")
    _validate_url(url)
    class HTTPSRedirectHandler(HTTPRedirectHandler):
        def redirect_request(self, request, file_pointer, code, message, headers, new_url):
            _validate_url(new_url)
            return super().redirect_request(
                request, file_pointer, code, message, headers, new_url
            )

    request = urllib.request.Request(url,headers={"User-Agent":"Bookcase-CLI/0.4"})
    try:
        opener = build_opener(HTTPSRedirectHandler())
        with opener.open(request,timeout=20) as response:
            content_type = response.headers.get_content_type()
            if not content_type.startswith("image/"):
                raise ValueError(f"Cover URL returned {content_type!r}, not an image.")
            declared = response.headers.get("Content-Length")
            if declared and int(declared) > max_bytes:
                raise ValueError("Cover image exceeds the configured size limit.")
            content = response.read(max_bytes + 1)
    except ValueError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Could not download cover image: {exc}") from exc
    if len(content) > max_bytes:
        raise ValueError("Cover image exceeds the configured size limit.")
    extension = mimetypes.guess_extension(content_type) or ".img"
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    directory = Path(cache_dir).expanduser() if cache_dir else default_cover_cache_dir()
    directory.mkdir(parents=True,exist_ok=True)
    target = directory / f"{digest}{extension}"
    temporary = target.with_suffix(target.suffix + ".part")
    try:
        temporary.write_bytes(content)
        temporary.replace(target)
    finally:
        if temporary.exists():
            temporary.unlink()
    with database(db_path) as con:
        con.execute(
            """INSERT INTO cover_cache(work_id,source_url,local_path,content_type,size_bytes)
               VALUES (?,?,?,?,?)
               ON CONFLICT(work_id) DO UPDATE SET source_url=excluded.source_url,
               local_path=excluded.local_path,content_type=excluded.content_type,
               size_bytes=excluded.size_bytes,cached_at=CURRENT_TIMESTAMP""",
            (int(row["work_id"]),url,str(target),content_type,len(content)),
        )
    return {"work_id":int(row["work_id"]),"title":row["title"],"path":str(target),
            "content_type":content_type,"size_bytes":len(content)}


def list_cached_covers(db_path: str) -> list[dict]:
    with database(db_path) as con:
        return [dict(row) for row in con.execute(
            """SELECT cc.*,w.title FROM cover_cache cc JOIN works w ON w.id=cc.work_id
               ORDER BY w.title COLLATE NOCASE"""
        )]


def clear_cached_covers(
    db_path: str, copy_id: int | None = None, *, cache_dir: str | Path | None = None
) -> int:
    directory = (Path(cache_dir).expanduser() if cache_dir else default_cover_cache_dir()).resolve()
    with database(db_path) as con:
        if copy_id is None:
            rows = con.execute("SELECT work_id,local_path FROM cover_cache").fetchall()
        else:
            row = con.execute("SELECT work_id FROM copies WHERE id=?",(copy_id,)).fetchone()
            if row is None:
                raise ValueError(f"Copy #{copy_id} was not found.")
            rows = con.execute(
                "SELECT work_id,local_path FROM cover_cache WHERE work_id=?",(row["work_id"],)
            ).fetchall()
        for row in rows:
            cached = Path(row["local_path"]).expanduser()
            try:
                if cached.resolve().is_relative_to(directory) and cached.is_file():
                    cached.unlink()
            except OSError:
                pass
            con.execute("DELETE FROM cover_cache WHERE work_id=?",(row["work_id"],))
        return len(rows)
