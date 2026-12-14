BEGIN;

ALTER TABLE works
    ADD COLUMN reading_status TEXT NOT NULL DEFAULT 'unread'
    CHECK (reading_status IN ('unread', 'reading', 'read', 'abandoned'));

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

PRAGMA user_version = 2;
COMMIT;
