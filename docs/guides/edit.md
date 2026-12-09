# Editing tracks by hand

`tunedex edit` sets fields and tags on the tracks you choose, the same values on every one of them. Use it to fix a wrong genre or key, or to tag a whole playlist at once.

```sh
tunedex edit --track ~/Music/a.mp3 --set genre=Techno --set year=2024   # show the change
tunedex edit --track ~/Music/a.mp3 --set genre=Techno --apply
tunedex edit --playlist Sets/Friday --add-tag peak --apply              # tag a playlist
tunedex edit --where "genre=Tech House" --set genre="Tech-House"         # rename a genre
tunedex edit --track ~/Music/a.mp3 --clear comment                       # empty a field
```

## Choosing the tracks

The tracks are chosen with the options of `tunedex list`: `--track` (an id or a file path), `--where`, `--any`, `--search`, `--under`, `--playlist`, `--source` and `--missing`. Run `tunedex list` with the same options first to see which tracks they choose. An edit needs at least one of them: it never covers the whole library by default.

## Fields and values

`--set FIELD=VALUE` sets a field and `--clear FIELD` empties it. The fields are the text fields (title, artist, album, album_artist, original_artist, genre, comment, grouping, composer, producer, lyricist, remixer, mix, label, extra1, extra2), year, track_number, disc_number, bpm, key, energy, rating and color.

- `key` takes Open Key (`1m`) or musical notation (`Am`, `F#m`); tunedex stores the key itself, so either gives the same result.
- `energy` goes from 0 to 10 and `rating` from 0 to 5.
- `color` is `#RRGGBB`, such as `#FF0000`.

A value a field does not take stops the whole edit with an error naming the field, and nothing is planned.

`--add-tag TAG` adds a tag to each chosen track that lacks it, and `--remove-tag TAG` removes it from those that have it. Each track keeps its other tags.

## What changes

The plan lists every changed track with each field before and after, marked `(edit)`. A field that already has the value is not listed. Only tunedex's library changes: run [`write-tags`](write-tags.md) to put the new values into the files, and export to carry them to other apps. Like every change, an edit can be undone from its [snapshot](snapshots.md).
