# Bookcase CLI

A local-first personal book collection manager for Python 3.11+, `uv`, and SQLite. It uses the
[`bookinfo`](https://pypi.org/project/bookinfo/) Python client for the free
[Shelf catalogue](https://shlf.bid/docs). The local SQLite database remains the source of truth
for owned copies and wishlist entries; browsing and editing saved records works offline.

## Features in 0.1

- Search Shelf by title, author, or ISBN.
- Look up ISBN-10 / ISBN-13 metadata.
- Add a physical copy with condition, shelf location, acquisition date, price, currency, and notes.
- List and inspect locally saved copies, with author and location filters.
- Edit or remove a physical copy.
- Add and manage wishlist entries by ISBN.
- Store works, authors, editions, copies, and wishlist rows separately in SQLite.
- Initialize the database automatically; explicit `init` is also available.

Version 0.1 intentionally does not include reading history, CSV import/export, barcode scanning,
recommendations, lending, or cover downloads.

## Requirements

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)
- Internet access only for `search`, `lookup`, `add`, and `wishlist add`

SQLite is included with Python. Shelf does not require an API key. The Bookinfo package handles
its own HTTP requests and retries transient service failures.

## Install for development

```bash
git clone https://github.com/bijumon/bookcase-cli.git
cd bookcase-cli
uv sync
uv run bookcase --help
```

Or run from the project without installing the executable globally:

```bash
uv run bookcase --version
```

## Database location

By default, the database is stored at:

```text
~/.local/share/bookcase/library.sqlite3
```

`XDG_DATA_HOME` is respected. Override the location with `--db` (global option, before the
subcommand) or `BOOKCASE_DB`:

```bash
uv run bookcase --db ./library.sqlite3 init
BOOKCASE_DB=./library.sqlite3 uv run bookcase list
```

## Commands

```bash
# Local database setup (other local commands create it automatically)
uv run bookcase init

# Search remote Shelf catalogue
uv run bookcase search "The Dispossessed" --limit 10
uv run bookcase search "Ursula K. Le Guin" --language en

# Inspect a remote ISBN record without saving it
uv run bookcase lookup 9780441013593
uv run bookcase lookup 9780441013593 --json

# Add an owned copy; repeat to record multiple physical copies
uv run bookcase add 9780441013593 \
  --location "Study Shelf A" --condition good \
  --acquired-on 2026-12-13 --price 499.00 --currency INR \
  --notes "Used paperback"

# Browse the local collection (no network access)
uv run bookcase list
uv run bookcase list --author Herbert
uv run bookcase list --location "Study"
uv run bookcase show 1
uv run bookcase show 1 --json

# Edit personal copy details
uv run bookcase edit 1 --location "Living Room Shelf" --condition like_new
uv run bookcase edit 1 --notes "Signed copy"

# Remove one physical copy (not every copy of the work)
uv run bookcase remove 1

# Wishlist
uv run bookcase wishlist add 9780547928227 --priority 2 --notes "Look for illustrated edition"
uv run bookcase wishlist list
uv run bookcase wishlist remove 1
```

Wishlist priorities range from 1 (highest) to 5 (lowest). Prices are stored as integer minor units
(for example, paise) and paired with a three-letter currency code to avoid floating-point errors.

## Data model

- `works`: the bibliographic work returned by Shelf, identified locally and optionally by Shelf ID.
- `authors` / `work_authors`: many-to-many author relationships and display order.
- `editions`: ISBN, publisher, publication year, language, page count and format.
- `copies`: individual physical copies and user-maintained details.
- `wishlist`: desired works/editions, priority and notes.

A work can have many editions, and an edition can have many physical copies. ISBNs are unique
when present, but an edition without an ISBN can still be stored. Deleting an owned copy does not
delete its bibliographic work record.

## Development and tests

```bash
uv run pytest
uv run ruff check src tests
```

The tests use temporary SQLite databases and synthetic catalogue records. They do not make network
requests. The Bookinfo adapter is isolated in `catalogue.py` to make API changes easier to handle.

## Data attribution

Book information is supplied by Shelf (`https://shlf.bid`), which aggregates Open Library,
Wikidata, Project Gutenberg, the Library of Congress, and national libraries. Shelf's API
attribution guidance asks clients to credit CiNii, NDL, BAnQ, BnF, NLK, NCL, and KB.

## License

MIT. See `LICENSE`.
