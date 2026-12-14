CREATE TABLE IF NOT EXISTS external_ids (
    id          INTEGER PRIMARY KEY,
    source      TEXT NOT NULL,
    external_id TEXT NOT NULL,
    work_id     INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source, external_id)
);
CREATE INDEX IF NOT EXISTS external_ids_work_id_idx ON external_ids(work_id);
PRAGMA user_version = 5;
