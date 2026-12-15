-- The date added holds the moment a track entered the library, in UTC, as the last played
-- time does. A stored day becomes that day at midnight UTC, in the tracks and in the merge
-- bases of imports, so that the next import takes the source's time without a conflict.
UPDATE tracks SET date_added = date_added || 'T00:00:00+00:00'
WHERE date_added IS NOT NULL AND length(date_added) = 10;

UPDATE source_values
SET field_values = json_set(
    field_values, '$.date_added', json_extract(field_values, '$.date_added') || 'T00:00:00+00:00'
)
WHERE json_type(field_values, '$.date_added') = 'text'
  AND length(json_extract(field_values, '$.date_added')) = 10;
