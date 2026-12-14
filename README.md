# Bookcase CLI

A local-first personal book collection manager for Python 3.11+, `uv`, and SQLite. It uses the
[`bookinfo`](https://pypi.org/project/bookinfo/) Python client for the free
[Shelf catalogue](https://shlf.bid/api). SQLite remains the source of truth for your owned copies,
reading activity, ratings, reviews, personal genres, and wishlist. Browsing and managing saved
records works offline.

## Features

### Version 0.1 — Collection fundamentals

- Search Shelf by title, author, or ISBN; look up ISBN-10 / ISBN-13 metadata.
- Add physical copies with condition, shelf location, acquisition date, price, currency, and notes.
- Keep works, editions, and physical copies separate; record multiple copies and editions.
- List, inspect, edit, and remove owned copies.
- Manage a wishlist with priorities and notes.

### Version 0.2 — Reading management

- Track current work status: `unread`, `reading`, `read`, or `abandoned`.
- Keep a dated reading-session history, including rereads.
- Record a 1–5 rating and written review for each finished session; update reviews later.
- View collection and reading statistics, including current-year completions and rating distribution.
- Filter the collection and reading views by author, genre, and reading status.
- Import Shelf genre/subject tags and assign personal genres locally.
- Migrate an existing v0.1 database automatically without losing collection records.

Version 0.2 intentionally does not include CSV import/export, barcode scanning, lending, recommendations,
or cover downloads.

### Version 0.3 — Book discovery

- Manage named series and optional sequence numbers for owned works.
- Find similar books through Shelf searches using an owned book's genres or authors.
- Search an author's bibliography.
- Get recommendations based on common authors and genres in your owned collection; already-owned works are excluded.

Series are curated locally. Catalogue discovery requires network access; recommendations are heuristic catalogue searches, not personalized machine-learning predictions.

## Requirements

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)
- Internet access only for `search`, `lookup`, `add`, and `wishlist add`

SQLite is included with Python. Shelf does not require an API key. The `bookinfo` package handles its
own HTTP requests and retries. Genre tags are imported from Shelf work records when available; local
genres can also be assigned independently.

## Install for development

```bash
git clone https://github.com/bijumon/bookcase-cli.git
cd bookcase-cli
uv sync
uv run bookcase --help
```

Or run through `uv` without installing the executable globally:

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

The database schema is versioned with `PRAGMA user_version`. Existing v0.1 databases are upgraded
automatically when a v0.2 command opens them. Back up the SQLite file before major upgrades as a
normal precaution.

## Commands

### Catalogue and collection

```bash
# Search the remote Shelf catalogue
uv run bookcase search "The Dispossessed" --limit 10
uv run bookcase search "Ursula K. Le Guin" --language en

# Inspect a remote ISBN record without saving it
uv run bookcase lookup 9780441013593
uv run bookcase lookup 9780441013593 --json

# Add an owned copy; repeat to record additional physical copies
uv run bookcase add 9780441013593 \
  --location "Study Shelf A" --condition good \
  --acquired-on 2026-12-13 --price 499.00 --currency INR \
  --notes "Used paperback"

# Browse the local collection (no network access)
uv run bookcase list
uv run bookcase list --author Herbert
uv run bookcase list --genre science-fiction
uv run bookcase list --status unread
uv run bookcase list --author Herbert --genre science-fiction --status read
uv run bookcase list --location "Study"
uv run bookcase show 1
uv run bookcase show 1 --json

# Edit personal copy details
uv run bookcase edit 1 --location "Living Room Shelf" --condition like_new
uv run bookcase edit 1 --notes "Signed copy"

# Remove one physical copy (not every copy of the work)
uv run bookcase remove 1
```

### Reading status, history, ratings, and reviews

```bash
# Start reading an owned copy (records today's date by default)
uv run bookcase reading start 1
uv run bookcase reading start 1 --date 2026-12-01

# Finish a session and save a rating/review
uv run bookcase reading finish 1 --rating 5 --review "A memorable read."

# Or mark an active session as abandoned
uv run bookcase reading abandon 2 --review "Will return to this later."

# Update a session's rating/review later
uv run bookcase reading review 1 --rating 4 --review "Still excellent on reread."

# Show the current status of owned works
uv run bookcase reading status
uv run bookcase reading status --status reading
uv run bookcase reading status --author Herbert --genre science-fiction

# View previous reading sessions, including rereads
uv run bookcase reading history
uv run bookcase reading history --status finished
uv run bookcase reading history --genre fantasy --json
```

A reading session is attached to a work and optionally to the owned copy used. A work can have only
one active session at a time. Finishing or abandoning a session updates the work's current status;
starting it again creates a new history row rather than overwriting an earlier read. Ratings and
reviews belong to individual sessions. Work status is shared by all physical copies of that work.

### Genres

Shelf tags are imported as genres when the catalogue record contains them. Personal genres can be
added or removed from the work represented by an owned copy:

```bash
uv run bookcase genre list
uv run bookcase genre add 1 "Space Opera"
uv run bookcase genre remove 1 "Space Opera"
```

Removing a genre removes its association from that work. A later Shelf metadata refresh can restore
a Shelf-sourced tag; personal genre associations are otherwise kept separate from imported tags.

### Book discovery

```bash
uv run bookcase series add 1 "The Expanse" --position 1
uv run bookcase series list
uv run bookcase series list --name "The Expanse"
uv run bookcase series remove 1 "The Expanse"

uv run bookcase similar 1 --limit 10
uv run bookcase bibliography "Ursula K. Le Guin"
uv run bookcase recommend --limit 10
```

Series associations are attached to works, so all physical copies share membership.

### Statistics and wishlist

```bash
# Collection and reading statistics (finished count defaults to the current year)
uv run bookcase stats
uv run bookcase stats --year 2026
uv run bookcase stats --json

# Wishlist
uv run bookcase wishlist add 9780547928227 --priority 2 --notes "Look for illustrated edition"
uv run bookcase wishlist list
uv run bookcase wishlist remove 1
```

Wishlist priorities range from 1 (highest) to 5 (lowest). Prices are stored as integer minor units
(for example, paise) and paired with a three-letter currency code to avoid floating-point errors.

## Data model

- `works`: bibliographic work, Shelf ID, catalogue metadata, and current reading status.
- `authors` / `work_authors`: many-to-many author relationships and display order.
- `editions`: ISBN, publisher, publication year, language, page count, and format.
- `copies`: individual physical copies and user-maintained ownership details.
- `genres` / `work_genres`: imported Shelf tags and user-managed genre associations.
- `reading_log`: dated reading sessions, status, rating, and review; supports rereads.
- `wishlist`: desired works/editions, priority, and notes.\n- `series` / `work_series`: local series names, work membership, and optional sequence order.

A work can have many editions, and an edition can have many physical copies. ISBNs are unique when
present, but an edition without an ISBN can still be stored. Removing an owned copy does not delete
its bibliographic work or its reading history.

## Development and tests

```bash
uv run pytest
uv run ruff check src tests
```

The tests use temporary SQLite databases and synthetic catalogue records. They do not make network
requests. The Bookinfo adapter is isolated in `catalogue.py`; database schema changes are tracked in
`migrations/`.

## Data attribution

Book information and genre tags are supplied by Shelf (`https://shlf.bid`), which aggregates Open
Library, Wikidata, Project Gutenberg, the Library of Congress, and national libraries. Shelf's API
attribution guidance asks clients to credit CiNii, NDL, BAnQ, BnF, NLK, NCL, and KB.

## License

MIT. See `LICENSE`.
