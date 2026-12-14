CREATE TABLE IF NOT EXISTS works (
    id                  INTEGER PRIMARY KEY,
    shelf_id            INTEGER UNIQUE,
    title               TEXT NOT NULL,
    subtitle            TEXT,
    description         TEXT,
    first_published_year INTEGER,
    language            TEXT,
    cover_url           TEXT,
    source_url          TEXT,
    metadata_json       TEXT,
    created_at          TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reading_status      TEXT NOT NULL DEFAULT 'unread'
                        CHECK (reading_status IN ('unread', 'reading', 'read', 'abandoned'))
);

CREATE TABLE IF NOT EXISTS authors (
    id              INTEGER PRIMARY KEY,
    shelf_author_id INTEGER UNIQUE,
    name            TEXT NOT NULL COLLATE NOCASE UNIQUE,
    created_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS work_authors (
    work_id     INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    author_id   INTEGER NOT NULL REFERENCES authors(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL DEFAULT 0,
    role        TEXT NOT NULL DEFAULT 'author',
    PRIMARY KEY (work_id, author_id, role)
);

CREATE TABLE IF NOT EXISTS editions (
    id              INTEGER PRIMARY KEY,
    work_id         INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    isbn10           TEXT,
    isbn13           TEXT,
    publisher        TEXT,
    publication_year INTEGER,
    language         TEXT,
    page_count       INTEGER,
    format           TEXT,
    cover_url        TEXT,
    metadata_json    TEXT,
    created_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (isbn10 IS NULL OR length(isbn10) = 10),
    CHECK (isbn13 IS NULL OR length(isbn13) = 13)
);

CREATE UNIQUE INDEX IF NOT EXISTS editions_isbn10_unique
    ON editions(isbn10) WHERE isbn10 IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS editions_isbn13_unique
    ON editions(isbn13) WHERE isbn13 IS NOT NULL;
CREATE INDEX IF NOT EXISTS editions_work_id_idx ON editions(work_id);

CREATE TABLE IF NOT EXISTS copies (
    id                  INTEGER PRIMARY KEY,
    work_id             INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    edition_id          INTEGER REFERENCES editions(id) ON DELETE SET NULL,
    condition           TEXT NOT NULL DEFAULT 'good'
                        CHECK (condition IN ('new', 'like_new', 'good', 'fair', 'poor', 'unknown')),
    location            TEXT,
    acquired_on         TEXT,
    purchase_price_minor INTEGER,
    purchase_currency   TEXT,
    notes               TEXT,
    created_at          TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (purchase_price_minor IS NULL OR purchase_price_minor >= 0),
    CHECK (purchase_currency IS NULL OR length(purchase_currency) = 3)
);
CREATE INDEX IF NOT EXISTS copies_work_id_idx ON copies(work_id);
CREATE INDEX IF NOT EXISTS copies_location_idx ON copies(location);

CREATE TABLE IF NOT EXISTS genres (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL COLLATE NOCASE UNIQUE,
    slug        TEXT UNIQUE,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS work_genres (
    work_id     INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    genre_id    INTEGER NOT NULL REFERENCES genres(id) ON DELETE CASCADE,
    source      TEXT NOT NULL DEFAULT 'shelf' CHECK (source IN ('shelf', 'user')),
    PRIMARY KEY (work_id, genre_id, source)
);
CREATE INDEX IF NOT EXISTS work_genres_genre_id_idx ON work_genres(genre_id);

CREATE TABLE IF NOT EXISTS reading_log (
    id          INTEGER PRIMARY KEY,
    work_id     INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    copy_id     INTEGER REFERENCES copies(id) ON DELETE SET NULL,
    status      TEXT NOT NULL CHECK (status IN ('reading', 'finished', 'abandoned')),
    started_on  TEXT NOT NULL,
    finished_on TEXT,
    rating      INTEGER CHECK (rating IS NULL OR rating BETWEEN 1 AND 5),
    review      TEXT,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (finished_on IS NULL OR finished_on >= started_on)
);
CREATE INDEX IF NOT EXISTS reading_log_work_id_idx ON reading_log(work_id);
CREATE INDEX IF NOT EXISTS reading_log_status_idx ON reading_log(status);
CREATE INDEX IF NOT EXISTS reading_log_finished_on_idx ON reading_log(finished_on);
CREATE UNIQUE INDEX IF NOT EXISTS reading_log_one_active_per_work
    ON reading_log(work_id) WHERE status = 'reading';

CREATE TABLE IF NOT EXISTS wishlist (
    id          INTEGER PRIMARY KEY,
    work_id     INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    edition_id  INTEGER REFERENCES editions(id) ON DELETE SET NULL,
    priority    INTEGER NOT NULL DEFAULT 3 CHECK (priority BETWEEN 1 AND 5),
    notes       TEXT,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS wishlist_priority_idx ON wishlist(priority, created_at);

CREATE TABLE IF NOT EXISTS series (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS work_series (
 work_id INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
 series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
 position INTEGER, PRIMARY KEY(work_id,series_id)
);
CREATE INDEX IF NOT EXISTS work_series_series_id_idx ON work_series(series_id);

CREATE TABLE IF NOT EXISTS loans (
 id INTEGER PRIMARY KEY, direction TEXT NOT NULL CHECK (direction IN ('lent','borrowed')),
 copy_id INTEGER REFERENCES copies(id) ON DELETE SET NULL, title TEXT NOT NULL,
 author TEXT, counterparty TEXT NOT NULL, started_on TEXT NOT NULL,
 due_on TEXT, returned_on TEXT, notes TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 CHECK (due_on IS NULL OR due_on >= started_on),
 CHECK (returned_on IS NULL OR returned_on >= started_on),
 CHECK (direction != 'lent' OR copy_id IS NOT NULL OR returned_on IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS loans_direction_status_idx ON loans(direction,returned_on,due_on);
CREATE INDEX IF NOT EXISTS loans_copy_id_idx ON loans(copy_id);
CREATE UNIQUE INDEX IF NOT EXISTS loans_one_active_lent_copy
 ON loans(copy_id) WHERE direction='lent' AND returned_on IS NULL AND copy_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS cover_cache (
 work_id INTEGER PRIMARY KEY REFERENCES works(id) ON DELETE CASCADE,
 source_url TEXT NOT NULL, local_path TEXT NOT NULL, content_type TEXT NOT NULL,
 size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
 cached_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS external_ids (
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, external_id TEXT NOT NULL,
    work_id INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(source, external_id)
);
CREATE INDEX IF NOT EXISTS external_ids_work_id_idx ON external_ids(work_id);
PRAGMA user_version = 5;
