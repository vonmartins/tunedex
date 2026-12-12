# Exporting to Mixxx

Write tunedex's library to Mixxx: tracks, tags, cues, loops, beat grids, playlists and crates.

**Quit Mixxx first.** tunedex refuses to write while Mixxx runs.

```sh
tunedex export mixxx                               # Mixxx's own library: show the plan
tunedex export mixxx --apply
tunedex export mixxx ~/mixxx-test --apply          # another profile
tunedex export mixxx --playlist Techno/Peak        # only some playlists
tunedex export mixxx --modified --apply            # only playlists changed since the last export
```

## What is written

- **Written:** track metadata, BPM and key, hot cues, the main cue, loops, beat grids, tracks Mixxx does not have yet, playlists and crates.
- **Kept as it is:** everything else in Mixxx's database, such as analysis data, cover art, ReplayGain, Auto DJ and history.
- **Never deleted:** nothing is removed from Mixxx, and tracks you removed from Mixxx are not brought back.
- **Not stored:** smartlists, tags and memory cues beyond the main cue cannot be stored in Mixxx. The plan lists them as [losses](../explanation/adapters.md).

## Playlists

- Playlists [copied from Mixxx](import-mixxx.md#playlists-and-crates) go back to the playlist or crate they came from, wherever they are in tunedex. If you renamed one, the Mixxx playlist or crate is renamed too. If it was deleted in Mixxx, it is created again.
- Other playlists become Mixxx playlists, and other crates Mixxx crates, named after their path: `Techno/Peak` is written as `Techno / Peak`. Inside the copy of `Mixxx/Playlists` or `Mixxx/Crates`, the name is the path below that folder. Where a list sits does not change its kind: a playlist inside `Mixxx/Crates` is written as a playlist.
- Every playlist written is linked to its Mixxx list: later exports update the same list even after a rename in tunedex, and imports do not copy it back.

## Conflicts

A field edited in Mixxx since the last import is left as Mixxx has it, and the plan shows a conflict. Import first to bring the Mixxx value into tunedex.

## Undoing an export

The previous database is kept as a snapshot. With Mixxx closed, `tunedex snapshot restore` puts it back; see [snapshots and restore](snapshots.md).
