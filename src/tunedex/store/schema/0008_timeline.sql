-- tunedex library database, schema version 8: the timeline of each track's cue, loop
-- and grid times, and the timing correction each import applied.

-- Column: tracks.timeline. Which timeline the track's times are on: 'file' (the audio
-- itself, as its header defines it) or an app's name, for times stored before timing
-- correction existed.
ALTER TABLE tracks ADD COLUMN timeline TEXT NOT NULL DEFAULT 'file'
    CHECK (timeline IN ('file', 'mixxx', 'rekordbox'));

-- Column: source_values.timing. The correction applied when the source's times were
-- last read, as JSON: {"case", "samples", "sample_rate", "table"}; NULL when none.
ALTER TABLE source_values ADD COLUMN timing TEXT
    CHECK (timing IS NULL OR (json_valid(timing) AND json_type(timing) = 'object'));

-- Times stored before this version were read as each app gave them. Released versions
-- read them only from Mixxx; development ones also from Rekordbox XML.
UPDATE tracks SET timeline = CASE
    WHEN EXISTS (SELECT 1 FROM source_values v
                 WHERE v.track_id = tracks.id AND v.source LIKE 'mixxx-%') THEN 'mixxx'
    ELSE 'rekordbox' END
WHERE (EXISTS (SELECT 1 FROM cues c WHERE c.track_id = tracks.id)
       OR EXISTS (SELECT 1 FROM beat_markers m WHERE m.track_id = tracks.id))
  AND EXISTS (SELECT 1 FROM source_values v
              WHERE v.track_id = tracks.id
                AND (v.source LIKE 'mixxx-%' OR v.source LIKE 'rekordbox-%'));
