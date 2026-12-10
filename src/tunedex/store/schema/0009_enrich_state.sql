-- tunedex library database, schema version 9: what enrich found for each track.

-- Table: enrich_state. The latest enrich outcome of a track and the ids it found, kept
-- since the outcome last changed. No row: enrich never tried the track. Fingerprints
-- stay in the enrich cache, never here.
CREATE TABLE enrich_state (
    track_id       TEXT PRIMARY KEY REFERENCES tracks (id) ON DELETE CASCADE,
    outcome        TEXT NOT NULL CHECK (outcome IN ('recognized', 'not_recognized',
                       'not_in_musicbrainz', 'ambiguous', 'rejected', 'id_conflict', 'failed')),
    -- UTC time, ISO 8601, when enrich found this state.
    tried_at       TEXT NOT NULL,
    -- 1 when a fingerprint was taken; 0 only for 'failed'.
    fingerprint    INTEGER NOT NULL CHECK (fingerprint IN (0, 1)),
    -- The best AcoustID match at or above the minimum score, and its score from 0 to 1.
    acoustid_id    TEXT,
    acoustid_score REAL CHECK (acoustid_score IS NULL OR acoustid_score BETWEEN 0 AND 1),
    -- The MusicBrainz recording and release of a recognized track.
    recording_id   TEXT,
    release_id     TEXT
) STRICT;
