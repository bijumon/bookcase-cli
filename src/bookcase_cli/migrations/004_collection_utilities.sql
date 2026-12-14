CREATE TABLE IF NOT EXISTS loans (
 id INTEGER PRIMARY KEY,
 direction TEXT NOT NULL CHECK (direction IN ('lent','borrowed')),
 copy_id INTEGER REFERENCES copies(id) ON DELETE SET NULL,
 title TEXT NOT NULL, author TEXT, counterparty TEXT NOT NULL,
 started_on TEXT NOT NULL, due_on TEXT, returned_on TEXT, notes TEXT,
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
 size_bytes INTEGER NOT NULL CHECK(size_bytes >= 0),
 cached_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
PRAGMA user_version=4;
