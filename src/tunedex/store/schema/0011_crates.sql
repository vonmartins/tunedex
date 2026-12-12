-- foreign_keys: off
-- tunedex library database, schema version 11: crates, sets of tracks without order or
-- repeats. The playlists copied from Mixxx crates become crates.

-- Table: playlist_nodes. Rebuilt to allow the 'crate' kind. Crates keep their tracks in
-- playlist_entries, each track once; their positions only keep a stable order.
CREATE TABLE playlist_nodes_new (
    id         TEXT PRIMARY KEY,
    -- Deleting a folder deletes everything below it.
    parent_id  TEXT REFERENCES playlist_nodes (id) ON DELETE CASCADE,
    position   INTEGER NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('folder', 'playlist', 'crate', 'smartlist')),
    name       TEXT NOT NULL,
    -- Smartlists only: 'all' or 'any'.
    match_mode TEXT CHECK (match_mode IN ('all', 'any')),
    unmapped   TEXT CHECK (unmapped IS NULL OR json_valid(unmapped)),
    CHECK ((kind = 'smartlist') = (match_mode IS NOT NULL))
) STRICT;

INSERT INTO playlist_nodes_new (id, parent_id, position, kind, name, match_mode, unmapped)
SELECT id, parent_id, position, kind, name, match_mode, unmapped FROM playlist_nodes;

DROP TABLE playlist_nodes;
ALTER TABLE playlist_nodes_new RENAME TO playlist_nodes;

CREATE UNIQUE INDEX playlist_nodes_by_parent ON playlist_nodes (coalesce(parent_id, ''), position);

-- Playlists linked to a Mixxx crate, and unlinked playlists below a folder linked to
-- Mixxx's Crates folder (until now exported as crates), become crates.
CREATE TEMP TABLE crate_ids (id TEXT PRIMARY KEY) STRICT;

INSERT OR IGNORE INTO crate_ids (id)
SELECT l.node_id FROM node_links l
JOIN playlist_nodes n ON n.id = l.node_id AND n.kind = 'playlist'
WHERE l.source LIKE 'mixxx-%' AND l.item_key LIKE 'crate:%';

WITH RECURSIVE below (id, kind) AS (
    SELECT n.id, n.kind FROM node_links l
    JOIN playlist_nodes n ON n.parent_id = l.node_id
    WHERE l.source LIKE 'mixxx-%' AND l.item_key = 'folder:Crates'
    UNION ALL
    SELECT n.id, n.kind FROM playlist_nodes n JOIN below b ON n.parent_id = b.id
)
INSERT OR IGNORE INTO crate_ids (id)
SELECT b.id FROM below b
WHERE b.kind = 'playlist'
  AND NOT EXISTS (SELECT 1 FROM node_links l WHERE l.node_id = b.id);

UPDATE playlist_nodes SET kind = 'crate' WHERE id IN (SELECT id FROM crate_ids);

-- Each track once, in the order of its first entry.
DELETE FROM playlist_entries
WHERE node_id IN (SELECT id FROM crate_ids)
  AND position > (
      SELECT min(e.position) FROM playlist_entries e
      WHERE e.node_id = playlist_entries.node_id AND e.track_id = playlist_entries.track_id
  );

CREATE TEMP TABLE crate_entries AS
SELECT node_id, track_id,
       row_number() OVER (PARTITION BY node_id ORDER BY position) - 1 AS position
FROM playlist_entries WHERE node_id IN (SELECT id FROM crate_ids);
DELETE FROM playlist_entries WHERE node_id IN (SELECT id FROM crate_ids);
INSERT INTO playlist_entries (node_id, position, track_id)
SELECT node_id, position, track_id FROM crate_entries;

DROP TABLE crate_entries;
DROP TABLE crate_ids;
