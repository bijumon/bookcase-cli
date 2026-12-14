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

### Goodreads import

- Preview a Goodreads library CSV before changing the database.
- Match previously imported books by Goodreads Book Id, then ISBN-13 / ISBN-10.
- Detect duplicate Goodreads IDs and ISBNs in the export, ambiguous ISBN matches, and
  ranked title/author candidates that require manual review.
- Resolve candidate matches interactively, or explicitly choose to create a new work or skip a row.
- Apply accepted rows transactionally with a conservative fill-empty policy by default.
- Optionally replace only Goodreads source metadata; Bookcase-managed status and other metadata
  remain untouched.
- Preserve Goodreads-specific shelves, shelf positions, private notes, counts, and source dates.
- Import catalogue works and editions only; Goodreads rows never create physical copies.

The Goodreads importer is separate from the Bookcase CSV/JSON backup importer. Preview is the
default; pass --apply to write changes:

```bash
uv run bookcase goodreads-import goodreads_library_export.csv
uv run bookcase goodreads-import goodreads_library_export.csv --apply

# Resolve title/author candidates during application
uv run bookcase goodreads-import goodreads_library_export.csv --apply --interactive

# Explicitly replace the nested Goodreads source metadata on matched works
uv run bookcase goodreads-import goodreads_library_export.csv --apply \
  --overwrite-policy replace-goodreads-metadata
```

Rows with unresolved duplicate/conflict candidates are skipped and included in the report. Re-running
the same export associates Goodreads IDs with existing works rather than inserting duplicate works.

Title/author similarity is advisory and never silently merges records. The interactive prompt lets
you select one of the ranked works, create a separate work, or skip the row. The default
fill-empty policy preserves existing Goodreads metadata; replace-goodreads-metadata replaces only
the nested Goodreads metadata object, not Bookcase-managed fields. Goodreads exports provide a
single Date Read value and a Read Count, not the dates of every reread: Bookcase imports the dated
event it can identify and preserves Read Count as source metadata rather than inventing sessions.
### Version 0.4 — Collection utilities

- Export/import collection records as CSV; export and restore full normalized collection data as JSON.
- Add a book by scanning an ISBN barcode with a terminal-compatible USB scanner.
- Track books lent to others and borrowed from others, including due and return dates.
- Search local titles, descriptions, authors, and genres using SQLite FTS5 when available.
- Optionally cache cover images on disk; downloads occur only when explicitly requested.

CSV import merges physical-copy rows. JSON restore preserves IDs and relationships and requires an
empty destination database. Cover cache files are machine-local and are not included in exports.
FTS5 depends on the SQLite features included in the Python build.

### Version 0.3 — Book discovery

- Manage named series and optional sequence numbers for owned works.
- Find similar books through Shelf searches using an owned book's genres or authors.
- Search an author's bibliography.
- Get recommendations based on common authors and genres in your owned collection; already-owned works are excluded.

Series are curated locally. Catalogue discovery requires network access; recommendations are heuristic catalogue searches, not personalized machine-learning predictions.

## Requirements

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)
- Internet access for Shelf catalogue lookups/searches and for explicitly downloading cover images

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
automatically when a newer command opens them. Migrations preserve existing collection records. Back up the SQLite file before major upgrades as a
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

# Browse the local catalogue, including works with no owned copies
uv run bookcase works list
uv run bookcase works list --author Herbert
uv run bookcase works list --status read
uv run bookcase works list --json

# Browse the local collection of owned physical copies (no network access)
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


### CSV and JSON import/export

```bash
uv run bookcase export ./collection.csv
uv run bookcase import ./collection.csv

# JSON preserves all local records and is restored into an empty database.
uv run bookcase export ./library.json
uv run bookcase --db ./restored.sqlite3 import ./library.json
```

CSV is spreadsheet-friendly and imports physical-copy rows, including bibliographic metadata and
current reading status. JSON is the full-fidelity backup format: it preserves IDs and relationships
for works, editions, copies, reading sessions, genres, wishlist, series, and loans. It refuses to
restore into a populated database. Cached image files are not included.

### ISBN barcode entry

A USB barcode scanner that types decoded characters into the terminal works as keyboard input.
Run without a value to scan interactively, or pass/pipeline the barcode:

```bash
uv run bookcase scan
uv run bookcase scan 9780441013593
printf '%s\\n' '9780441013593' | uv run bookcase scan
```

Bookland EAN-13 (978/979) and ISBN-10 values are validated before Shelf lookup. This uses terminal
scanner input rather than camera-based scanning.

### Lending and borrowing

```bash
uv run bookcase loan lend 1 "Alex" --due-date 2027-01-15
uv run bookcase loan borrow "A borrowed title" "Morgan" --author "A. Writer"
uv run bookcase loan list
uv run bookcase loan list --direction lent --all
uv run bookcase loan return 1
```

Lent books are linked to owned copies and the same copy cannot have multiple active loans.
Borrowed books are tracked separately and do not become owned copies.

### Local full-text search

```bash
uv run bookcase find "clockwork garden"
uv run bookcase find "Ada Example" --json
```

Search is local/offline and covers titles, subtitles, descriptions, authors, and genres. It requires
SQLite FTS5 support; when unavailable, other Bookcase features continue to work.

### Optional cover-image cache

```bash
uv run bookcase cover cache 1
uv run bookcase cover list
uv run bookcase cover clear 1
```

Downloads are explicit, HTTPS-only, and limited to 20 MiB by default. Files are stored under
`$XDG_CACHE_HOME/bookcase/covers` or `~/.cache/bookcase/covers`. Use `--directory` for a custom
location.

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
- `wishlist`: desired works/editions, priority, and notes.\n- `series` / `work_series`: local series names, work membership, and optional sequence order.\n- `loans`: lent/borrowed transactions, dates, counterparties, and returns.\n- `cover_cache`: local cover-file metadata (not included in exports).\n- `works_fts`: optional FTS5 index maintained by SQLite triggers.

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
