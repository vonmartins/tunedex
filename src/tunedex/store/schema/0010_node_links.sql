-- tunedex library database, schema version 10: playlists linked to the source items
-- they were copied from or exported to.

-- Table: node_links. Per source, the tunedex node each source item (a playlist, crate or
-- folder, by the key the adapter gives it) is linked to. NULL node: the node was
-- deleted, and the item is dismissed: imports do not copy it again.
CREATE TABLE node_links (
    source   TEXT NOT NULL REFERENCES sources (name) ON DELETE CASCADE,
    item_key TEXT NOT NULL,
    node_id  TEXT REFERENCES playlist_nodes (id) ON DELETE SET NULL,
    PRIMARY KEY (source, item_key)
) STRICT;

CREATE UNIQUE INDEX node_links_node ON node_links (source, node_id) WHERE node_id IS NOT NULL;
