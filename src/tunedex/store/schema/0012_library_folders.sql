-- tunedex library database, schema version 12: the library's music folders.

-- Table: library_folders. The folders the user chose as holding their music, scanned
-- together when a scan names no folder. Paths are normalized and absolute; position
-- keeps the order they were added in.
CREATE TABLE library_folders (
    path     TEXT PRIMARY KEY,
    position INTEGER NOT NULL UNIQUE
) STRICT;

-- Scans look up files moved in from elsewhere in the library by size and quick hash.
CREATE INDEX file_state_by_hash ON file_state (size, quick_hash);
