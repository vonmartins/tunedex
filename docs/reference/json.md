# JSON formats

With `--json`, a command prints exactly one JSON document on standard output and nothing else. Questions and progress go to standard error. An error is a [JSON error document](errors.md) on standard error.

Every document starts with `format`, which names it, and `version`. A new version means an incompatible change, such as a field removed, renamed or given another meaning. New fields can appear without a new version, so a client should ignore the fields it does not know.

| Format | Version | Printed by |
|---|---|---|
| [`tunedex-plan`](#tunedex-plan) | 3 | `scan`, `library add`, `library remove`, `library main`, the `playlist`, `crate`, `smartlist` and `folder` commands that change the tree, `relocate`, `fix`, `enrich`, `dupes --merge`, `write-tags`, `rename`, `import mixxx`, `import beets`, `export m3u`, `export mixxx` |
| [`tunedex-status`](#tunedex-status) | 1 | `status` |
| [`tunedex-tracks`](#tunedex-tracks) | 1 | `list` |
| [`tunedex-track`](#tunedex-track) | 1 | `show` (with `artwork` when `--artwork` is given) |
| [`tunedex-playlists`](#tunedex-playlists) | 1 | `playlists` |
| [`tunedex-playlist`](#tunedex-playlist) | 1 | `playlist show`, `crate show`, `smartlist show`, `folder show`, and `library.playlist` in [`tunedex rpc`](rpc.md) |
| [`tunedex-waveforms`](#tunedex-waveforms) | 1 | `waveforms` |
| [`tunedex-dupes`](#tunedex-dupes) | 1 | `dupes` |
| [`tunedex-folders`](#tunedex-folders) | 1 | `library` |
| [`tunedex-values`](#tunedex-values) | 1 | `values` |
| [`tunedex-snapshots`](#tunedex-snapshots) | 1 | `snapshot list` |
| [`tunedex-restore`](#tunedex-restore) | 1 | `snapshot restore` |

Conventions in every format:

- **Times** are integer microseconds (`duration_us`, `start_us`).
- **Dates** are ISO 8601 text: `2026-10-30`, and `2026-10-30T19:39:27+00:00` with a time.
- **Paths** are absolute paths on this computer, as text.
- **Unknown values** are `null`; a field is never left out.

## `tunedex-plan`

**Version 3.** Every command that changes something prints its plan. Without `--apply` this is a dry run and `result` is `null`. With `--apply`, the same document also carries the result.

```json
{
  "format": "tunedex-plan",
  "version": 3,
  "target": "m3u-568b52ce5ecb",
  "title": "export m3u to /home/ana/playlists",
  "location": "/home/ana/playlists",
  "empty": false,
  "tracks": [],
  "refreshed": 0,
  "rebased": 0,
  "playlists": [
    {
      "change": "added",
      "path": ["Sets", "Friday"],
      "kind": "playlist",
      "entries_added": ["/home/ana/Music/techno/a.mp3", "/home/ana/Music/techno/b.mp3"],
      "entries_removed": [],
      "reordered": false,
      "moved": false,
      "renamed_from": null
    }
  ],
  "untouched_playlists": 0,
  "folders": [],
  "files": [
    {
      "path": "/home/ana/playlists/Sets/Friday.m3u8",
      "action": "create",
      "bytes": 292,
      "sha256_before": null,
      "sha256_after": "834823acbe34b22a240548e1e51a87b08fb431e2a4cd44d6ed9930c5e2a9808e",
      "description": "create playlist 'Friday' (2 entries)"
    }
  ],
  "trash": [],
  "losses": [
    {
      "kind": "field:bpm",
      "description": "bpm is not stored",
      "count": 2,
      "examples": ["Velk - Rise", "Arno - Fall"]
    }
  ],
  "warnings": [],
  "conflicts": [],
  "tags": [],
  "timing": null,
  "snapshot_bytes": 0,
  "result": {
    "status": "applied",
    "snapshot": "000001-20261030T193927Z",
    "files_written": 1,
    "operations_applied": 0,
    "files_trashed": 0,
    "files_renamed": 0,
    "warnings": []
  }
}
```

| Field | Type | Meaning |
|---|---|---|
| `target` | string | What the plan changes: `library` for the tunedex library, `tags` for the tags of audio files, `renames` for file names, or `<adapter>-<12 hex digits>` for an export target. Snapshots are kept per target. |
| `title` | string | A one-line description of the plan. |
| `location` | string or null | The folder or file the plan writes to; `null` for the library. |
| `empty` | boolean | `true` when there is nothing to do. |
| `tracks` | array of [track changes](#track-change) | Tracks added, updated, moved, missing, present again or merged. A renamed file is a moved track. |
| `refreshed` | integer | Files whose recorded state was refreshed without any field change (scans only). |
| `rebased` | integer | Tracks whose import base was updated without any field change (imports only). |
| `playlists` | array of [playlist changes](#playlist-change) | Folders, playlists, crates and smartlists added, updated or removed. |
| `untouched_playlists` | integer | Playlists in the target that the library does not have. They are left alone (exports only). |
| `folders` | array | Library folders added, removed or made main (`tunedex library` commands only): `change` (`added`, `removed` or `main`) and `path`. |
| `files` | array of [file changes](#file-change) | Every file the apply would write (exports only). |
| `trash` | array | Files the apply would move to the system trash: duplicate audio files (`dupes --merge`), or files that are neither audio nor playlists (`organize --clean`). Each has `path` and `bytes`. |
| `losses` | array of [losses](#loss) | What the target cannot keep. |
| `warnings` | array of strings | Things to know before applying. |
| `conflicts` | array of [conflicts](#conflict) | Fields edited in tunedex whose tag also changed in the file (scans). tunedex's value is kept. |
| `tags` | array of [tag writes](#tag-write) | Audio files whose tags the apply would write (`write-tags` only). |
| `snapshot_bytes` | integer | About how much the tag snapshot takes, in bytes (`write-tags` only; 0 otherwise). |
| `timing` | [timing](#timing) or null | How cue and grid times were moved between the app's timeline and the files' (imports and exports); `null` when the plan reads or writes no times. |
| `result` | [result](#result) or null | What the apply did; `null` in a dry run. |

### Track change

| Field | Type | Meaning |
|---|---|---|
| `change` | string | `added`, `updated`, `moved`, `missing`, `present` or `merged`. |
| `track_id` | string or null | The track's id; `null` for a track the plan adds. |
| `path` | string | The track's path, after the change. |
| `old_path` | string or null | For a moved track, the path before. |
| `merged_into` | string or null | For a merged track, the path of the track it was merged into. |
| `name` | string | How the track is shown: `artist - title`, or the file name. |
| `fields` | array | Each changed field: `field`, `before`, `after`, and `by`, the fix, rule or source that made the change, `edit` for an edit by hand (or `null`). For an added track, every field it has, from `null`. |

### Timing

```json
{
  "corrected": 9,
  "not_corrected": [
    {
      "reason": "no_offset_for_case",
      "detail": "MP3 with an Info frame by another encoder",
      "tracks": 1,
      "text": "no offset is measured for MP3 with an Info frame by another encoder"
    }
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `corrected` | integer | Tracks whose times were moved by the measured offset of the app for their file. |
| `not_corrected` | array | Tracks whose times were taken unchanged, by reason: `reason`, a stable code (`no_offset_for_case`, `file_missing`, `file_unreadable`, `unmeasured_platform` or `unmeasured_version`); `detail`, what it is about (the timing case, the system or the app version), or `null`; `tracks`, how many; and `text`, the reason for people. |

See [Timing offsets](../guides/timing.md).

### Tag write

```json
{
  "track_id": "0b5a4ba6-41a4-4f06-9a59-4d8b2b5c46a1",
  "path": "/home/ana/Music/dl/galaxy.mp3",
  "name": "Sam Paganini - Galaxy",
  "fields": [
    {"field": "title", "before": "Galaxy [www.slider.kz]", "after": "Galaxy", "by": null},
    {"field": "comment", "before": "00000EC8 00000EC8", "after": null, "by": null}
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `track_id`, `path`, `name` | strings | The track and its file. |
| `fields` | array | Each field to write: `field`, `before` (the value in the file now) and `after` (the library's value, written to the file). An `after` of `null` removes the field from the file. `by` is always `null`. |

### Playlist change

| Field | Type | Meaning |
|---|---|---|
| `change` | string | `added`, `updated` or `removed`. |
| `path` | array of strings | The names from the top folder down to this node. |
| `kind` | string | `folder`, `playlist`, `crate` or `smartlist`. |
| `entries_added`, `entries_removed` | arrays of strings | Paths of the tracks added to or removed from the playlist. |
| `reordered` | boolean | Whether the order of the entries changed. |
| `moved` | boolean | Whether the node was placed elsewhere among the nodes of the same folder, or of the top. A node taken to another folder has `renamed_from` instead. |
| `renamed_from` | array of strings or null | The previous path of a renamed node. |

### File change

| Field | Type | Meaning |
|---|---|---|
| `path` | string | The file to write. |
| `action` | string | `create` or `update`. |
| `bytes` | integer | The size of the new content. |
| `sha256_before` | string or null | The hash of the file when the plan was made; `null` for a new file. The apply stops with `stale_target` if it no longer matches. |
| `sha256_after` | string | The hash of the new content. |
| `description` | string | What the change is, in words. |

### Loss

| Field | Type | Meaning |
|---|---|---|
| `kind` | string | What is lost, such as `field:bpm` or `tracks-outside-playlists`. |
| `description` | string | The loss in words. |
| `count` | integer | How many tracks or items it affects. |
| `examples` | array of strings | A few of them, by name. |

### Conflict

| Field | Type | Meaning |
|---|---|---|
| `track_id`, `path`, `name` | strings | The track. |
| `field` | string | The field. |
| `library_value` | any | The value in tunedex, which is kept. |
| `file_value` | any | The value now in the file's tags. |

### Result

| Field | Type | Meaning |
|---|---|---|
| `status` | string | `applied`; `declined` when the confirmation was refused; `nothing` when the plan was empty. |
| `snapshot` | string or null | The snapshot taken before writing. |
| `files_written` | integer | Files written to the target; for `write-tags`, the audio files whose tags were written. |
| `operations_applied` | integer | Changes written to the library. |
| `files_trashed` | integer | Files moved to the system trash (`dupes --merge`, `organize --clean`). |
| `files_renamed` | integer | Audio files renamed or moved (`rename`, `organize`). |
| `warnings` | array of strings | Problems that did not stop the apply, such as a file that could not be trashed. |

## `tunedex-status`

**Version 1.** A summary of the library.

```json
{
  "format": "tunedex-status",
  "version": 1,
  "home": "/home/ana/.local/share/tunedex",
  "library_exists": true,
  "tracks": 4,
  "missing": 0,
  "playlists": 2,
  "crates": 0,
  "smartlists": 0,
  "folders": 1,
  "sources": [{"name": "mixxx", "imported_at": "2026-10-30T19:20:02+00:00"}],
  "snapshots": [
    {
      "target": "library",
      "id": "000003-20261030T193927Z",
      "created_at": "2026-10-30T19:39:27+00:00",
      "reason": "scan /home/ana/Music"
    }
  ],
  "duplicate_groups": 1,
  "locations": [
    {"name": "mixxx", "import": "/home/ana/.mixxx/mixxxdb.sqlite", "export": "/home/ana/.mixxx/mixxxdb.sqlite", "found": true},
    {"name": "rekordbox", "import": null, "export": null, "found": false},
    {"name": "beets", "import": "/home/ana/.config/beets/library.db", "export": null, "found": false},
    {"name": "m3u", "import": null, "export": null, "found": false}
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `home` | string | The home directory in use. |
| `library_exists` | boolean | `false` when nothing was applied to this home yet. The counts are then 0. |
| `tracks`, `missing` | integers | Tracks in the library, and how many of their files are not on this computer. |
| `playlists`, `crates`, `smartlists`, `folders` | integers | Nodes in the playlist tree. |
| `sources` | array | Each source imported from, with `name` and `imported_at`. |
| `snapshots` | array | The newest snapshot of each target: `target`, `id`, `created_at`, `reason`. |
| `duplicate_groups` | integer | Groups that `tunedex dupes` would report. |
| `locations` | array | `tunedex status` only, not `library.status`: where each app's library is when no location is given, as `library.locations` in [`tunedex rpc`](rpc.md) lists them: `name`, the `import` and `export` paths or `null`, and whether it is `found` there. |

## `tunedex-tracks`

**Version 1.** The tracks that match the filters, by artist and title unless sorted otherwise.

```json
{
  "format": "tunedex-tracks",
  "version": 1,
  "tracks": [
    {
      "path_origin": "/home/ana/Music/techno/a.mp3",
      "id": "50a8cc13-633d-4e86-b983-5d263d6c0c09",
      "path": "/home/ana/Music/techno/a.mp3",
      "title": "Rise",
      "artist": "Velk",
      "genre": "Techno",
      "bpm": 132.0,
      "key": {"open_key": "8m", "musical": "Bbm"},
      "duration_us": 386856000,
      "bitrate": 320,
      "file_format": "mp3",
      "tags": [],
      "cues": [],
      "beatgrid": null,
      "timeline": "file",
      "enrich": null,
      "unmapped": {},
      "present": true,
      "position": null
    }
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `tracks` | array of [tracks](#track) | The matching tracks. |
| `tracks[].present` | boolean | Whether the track's file is on this computer. Only the listed tracks are checked. |
| `tracks[].position` | integer or null | With exactly one playlist and the sort `position`, each entry of the playlist is a row, a repeated track once per entry, and this is the entry's position from 0. Other filters still apply, and rows keep their real positions. `null` in every other listing. |

The example is shortened: every [track](#track) field is always present. Over `tunedex rpc`, `library.tracks` adds `total`, `duration_us` (the summed length of every selected track, before paging) and `offset`; see the [protocol reference](rpc.md#librarytracks).

### Track

| Field | Type | Meaning |
|---|---|---|
| `id` | string | A stable UUID, assigned on first import. It never changes, even when the file moves. |
| `path` | string | The normalized path, used to recognize the same file across imports. |
| `path_origin` | string | The path exactly as the source gave it. |
| `title`, `artist`, `album`, `album_artist`, `original_artist`, `genre`, `composer`, `producer`, `lyricist`, `remixer`, `mix`, `label`, `grouping`, `comment`, `extra1`, `extra2` | string or null | Text tags. |
| `year`, `track_number`, `disc_number` | integer or null | |
| `bpm` | number or null | Beats per minute, as stored. |
| `key` | object or null | The musical key in both notations: `open_key` (`1m`–`12m`, `1d`–`12d`) and `musical` (`Am`, `C`, ...). |
| `key_original` | string or null | The key as the source wrote it. |
| `rating` | integer or null | 0 to 5. |
| `color` | string or null | `#rrggbb`. |
| `play_count` | integer or null | |
| `date_added` | string or null | When the track entered the library, in UTC: `2026-12-12T18:04:31+00:00`. A scan gives the moment of the scan; an import keeps the source's time, or midnight of the day when the source has only a day (Rekordbox). |
| `date_modified`, `release_date` | string or null | Days: `2026-12-12`. |
| `last_played` | string or null | Date and time, in UTC. |
| `duration_us` | integer or null | Length in microseconds. |
| `bitrate`, `sample_rate` | integer or null | In kbit/s and Hz. |
| `file_format` | string or null | `mp3`, `flac`, `wav`, `aiff`, `m4a`, ... |
| `energy`, `danceability`, `happiness`, `popularity` | integer or null | 0 to 10. |
| `tags` | array of strings | Free tags. |
| `cues` | array | Cues and loops: `kind` (`hot`, `memory` or `loop`), `start_us`, `slot` (the hot-cue pad, or `null`), `name`, `color`, `end_us` (loops only), `active`, `unmapped`. |
| `beatgrid` | object or null | `markers`: each with `position_us`, `bpm`, and `beat`, its place in the bar (1–4). Several markers mean tempo changes. |
| `timeline` | string | The timeline of the cue, loop and grid times: `file`, the audio itself as the file's own header defines it, or `mixxx` or `rekordbox` for times stored before timing correction, still as that app placed them. See [Timing offsets](../guides/timing.md). |
| `enrich` | object or null | What enrich found the last time its outcome changed; `null` until [enrich](../guides/enrich.md#enrich-state) tries the track. See [Enrich state](#enrich-state). |
| `unmapped` | object | Fields a source has that tunedex does not model. They are kept so they can be written back. |

### Enrich state

| Field | Type | Meaning |
|---|---|---|
| `outcome` | string | `recognized`, `not_recognized`, `not_in_musicbrainz`, `ambiguous`, `rejected`, `id_conflict` or `failed`. See the [enrich guide](../guides/enrich.md#enrich-state). |
| `tried_at` | string | When enrich found this state: ISO 8601 date and time in UTC. |
| `fingerprint` | boolean | Whether a fingerprint was taken; `false` only when `failed`. The fingerprint is never stored in the library. |
| `acoustid_id`, `acoustid_score` | string and number, or null | The best AcoustID match and its score (0 to 1), when it reached the minimum score. |
| `recording_id`, `release_id` | string or null | The MusicBrainz recording and release of a recognized track. |

## `tunedex-track`

**Version 1.** One track, with where it is used.

```json
{
  "format": "tunedex-track",
  "version": 1,
  "track": {"id": "50a8cc13-633d-4e86-b983-5d263d6c0c09", "path": "/home/ana/Music/techno/a.mp3"},
  "present": true,
  "playlists": ["Sets/Friday"],
  "sources": ["mixxx"]
}
```

| Field | Type | Meaning |
|---|---|---|
| `track` | [track](#track) | Every field of the track (shortened in the example). |
| `present` | boolean | Whether the file is on this computer. |
| `playlists` | array of strings | Paths of the playlists, crates and smartlists that hold the track, in tree order. |
| `sources` | array of strings | The sources it was imported from, sorted. |
| `artwork` | object | Only with `tunedex show --artwork FILE`: the saved cover's `path` (`FILE`), `media_type`, `width` and `height`, as `track.artwork` in [`tunedex rpc`](rpc.md) gives them. |

## `tunedex-playlists`

**Version 1.** The playlist tree, depth first.

```json
{
  "format": "tunedex-playlists",
  "version": 1,
  "nodes": [
    {"id": "0b9e4c1a-7d2f-4e8b-9a61-3c5d2e7f8a10", "name": "Sets", "kind": "folder", "depth": 0, "tracks": null, "path": "Sets", "entries": null},
    {"id": "5a1f2b3c-4d5e-4f60-8a7b-9c0d1e2f3a4b", "name": "Friday", "kind": "playlist", "depth": 1, "tracks": 2, "path": "Sets/Friday", "entries": 2},
    {"id": "c3d4e5f6-a7b8-4c9d-8e0f-1a2b3c4d5e6f", "name": "Saturday", "kind": "playlist", "depth": 1, "tracks": 1, "path": "Sets/Saturday", "entries": 1}
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `nodes` | array | Each folder, playlist, crate and smartlist, in tree order. |
| `nodes[].id` | string | The node's id. It stays the same while the node exists, also when it is renamed or moved. |
| `nodes[].kind` | string | `folder`, `playlist`, `crate` or `smartlist`. A crate holds each track once and has no order of its own: its tracks have no `position`. |
| `nodes[].depth` | integer | 0 for the top level. |
| `nodes[].tracks` | integer or null | Tracks in a playlist or crate, or selected by a smartlist; `null` for folders. |
| `nodes[].path` | string | The path that `--playlist` takes, such as `Sets/Friday`. `--playlist` also takes the `id`, which works for names that hold a `/`. |
| `nodes[].entries` | integer or null | A playlist's entries, a repeated track counted each time; `null` for folders, crates and smartlists. When it is above `tracks`, the playlist repeats tracks. |

## `tunedex-playlist`

**Version 1.** One folder, playlist, crate or smartlist, as `library.playlist` in [`tunedex rpc`](rpc.md) gives it.

```json
{
  "format": "tunedex-playlist",
  "version": 1,
  "node": {
    "id": "9d8c7b6a-5f4e-4d3c-8b2a-1f0e9d8c7b6a",
    "name": "Peak time",
    "kind": "smartlist",
    "path": "Sets/Peak time",
    "tracks": 42,
    "entries": null,
    "match": "all",
    "rules": [
      {"field": "bpm", "op": "gte", "values": [128], "where": "bpm>=128"},
      {"field": "genre", "op": "starts_with", "values": ["Tech"], "where": null}
    ]
  }
}
```

| Field | Type | Meaning |
|---|---|---|
| `node.id`, `node.name`, `node.kind`, `node.path`, `node.tracks`, `node.entries` | | As in [`tunedex-playlists`](#tunedex-playlists). |
| `node.match` | string or null | `all` or `any` for a smartlist; `null` for other nodes. |
| `node.rules` | array or null | A smartlist's rules; `null` for other nodes. |
| `node.rules[].field`, `node.rules[].op`, `node.rules[].values` | | The rule as stored. |
| `node.rules[].where` | string or null | The rule as a [`--where` expression](rules.md#-where), or `null` when no where expression can write it, such as `starts_with`. |

## `tunedex-values`

**Version 1.** The distinct values of one field among the selected tracks, as `tunedex values FIELD --json` and `library.values` in [`tunedex rpc`](rpc.md) give them.

```json
{
  "format": "tunedex-values",
  "version": 1,
  "field": "genre",
  "values": [
    {"value": "Techno", "count": 340},
    {"value": "House", "count": 212}
  ],
  "total": 3,
  "empty": 12
}
```

| Field | Type | Meaning |
|---|---|---|
| `field` | string | The field, as [`--where`](rules.md#-where) names it. |
| `values` | array | The values, most held first, then by value. |
| `values[].value` | string, number | The value, as track documents give it, with `key` in Open Key notation and dates as ISO text. |
| `values[].count` | integer | How many selected tracks hold it. |
| `total` | integer | The number of distinct values, before `--limit`. |
| `empty` | integer | Selected tracks without a value. They are not listed. |

Values are grouped as `--where` compares them, so `FIELD=VALUE` with a listed value selects exactly `count` tracks. Text values that differ only in case are one value, shown in the spelling most of its tracks use. On `tags`, each tag counts on its own. A value is listed as stored, whatever characters it holds: `--where` takes everything after the operator as the value, without its outer spaces.

## `tunedex-waveforms`

**Version 1.** The waveforms `tunedex waveforms` made or found in the cache: one entry per track and kind.

```json
{
  "format": "tunedex-waveforms",
  "version": 1,
  "waveforms": [
    {
      "track_id": "50a8cc13-633d-4e86-b983-5d263d6c0c09",
      "path_origin": "/home/ana/Music/techno/a.mp3",
      "kind": "overview",
      "path": "/home/ana/.local/share/tunedex/cache/waveforms/3f1c….overview",
      "bins": 1024,
      "bins_per_second": null,
      "duration_us": 362500000
    }
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `track_id`, `path_origin` | string | The track. |
| `kind` | string | `overview` or `detail`. |
| `path` | string or null | The cached file of `bins × 5` bytes, as `track.waveform` in [`tunedex rpc`](rpc.md) describes; `null` when the file is missing or cannot be decoded. |
| `bins` | integer | Bins in the file; 0 without one. |
| `bins_per_second` | integer or null | 150 for `detail`; `null` for `overview`. |
| `duration_us` | integer or null | The decoded length of the audio. |

## `tunedex-folders`

**Version 1.** The library folders, as `tunedex library --json` and `library.folders` in [`tunedex rpc`](rpc.md) give them. `tunedex scan` with no folder scans them all.

```json
{
  "format": "tunedex-folders",
  "version": 1,
  "folders": [
    {"path": "/home/ana/Music", "found": true, "main": true},
    {"path": "/media/usb/Music", "found": false, "main": false}
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `folders` | array | The library folders, in the order they were added. |
| `folders[].path` | string | The folder, absolute, with `/` between its parts. |
| `folders[].found` | boolean | Whether it is a folder on this computer now. A scan skips the ones not found and leaves their tracks as they are. |
| `folders[].main` | boolean | Whether `tunedex organize` moves the files into this folder. When there are library folders, exactly one is main. |

## `tunedex-dupes`

**Version 1.** Groups of tracks that are the same song. The suggested track to keep comes first.

```json
{
  "format": "tunedex-dupes",
  "version": 1,
  "groups": [
    {
      "name": "Arno - Glow",
      "reason": "playlists",
      "tracks": [
        {
          "track_id": "2bbb4707-8d7d-4e1a-8200-7ebfa80f7371",
          "path": "/home/ana/Music/house/c.mp3",
          "format": "mp3",
          "bitrate": 320,
          "duration_us": 301000000,
          "cues": 0,
          "playlists": 1,
          "present": true,
          "suggested": true
        },
        {
          "track_id": "3cade962-60b1-4d52-afde-a4b5f88881e9",
          "path": "/home/ana/Music/house/c copy.mp3",
          "format": "mp3",
          "bitrate": 320,
          "duration_us": 301000000,
          "cues": 0,
          "playlists": 0,
          "present": true,
          "suggested": false
        }
      ]
    }
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `groups[].name` | string | The song, as `artist - title`. |
| `groups[].reason` | string | Why the first track is suggested over the second: `file present`, `lossless`, `bitrate`, `cues`, `beat grid`, `playlists`, `oldest` or `path`. |
| `groups[].tracks` | array | The tracks, best first. Each has `track_id`, `path`, `format`, `bitrate`, `duration_us`, `cues` (a count), `playlists` (a count), `present` and `suggested`. |

## `tunedex-snapshots`

**Version 1.** The snapshots of every target, newest first within each target.

```json
{
  "format": "tunedex-snapshots",
  "version": 1,
  "snapshots": [
    {
      "target": "m3u-568b52ce5ecb",
      "id": "000001-20261030T193927Z",
      "created_at": "2026-10-30T19:39:27.271558+00:00",
      "reason": "export m3u to /home/ana/playlists",
      "tunedex_version": "0.1.0",
      "files": ["/home/ana/playlists/Sets/Friday.m3u8", "/home/ana/playlists/Sets/Saturday.m3u8"]
    }
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `snapshots[].target` | string | The target the snapshot belongs to, as in a plan. |
| `snapshots[].id` | string | The id that `snapshot restore` takes. |
| `snapshots[].created_at` | string | When it was taken. |
| `snapshots[].reason` | string | The plan it was taken before. |
| `snapshots[].tunedex_version` | string | The tunedex version that took it. |
| `snapshots[].files` | array of strings | The files it holds. |

## `tunedex-restore`

**Version 1.** What restoring a snapshot does. Without `--apply`, `result` is left out.

```json
{
  "format": "tunedex-restore",
  "version": 1,
  "target": "m3u-568b52ce5ecb",
  "snapshot": "000001-20261030T193927Z",
  "files": [
    {"path": "/home/ana/playlists/Sets/Friday.m3u8", "action": "put_back"},
    {"path": "/home/ana/playlists/Sets/New.m3u8", "action": "remove"}
  ],
  "renames": [],
  "result": {"status": "restored", "pre_restore": "000002-20261030T194502Z"}
}
```

| Field | Type | Meaning |
|---|---|---|
| `target`, `snapshot` | strings | What is restored. |
| `files[].action` | string | `put_back`: the file returns to its content in the snapshot. `remove`: the file did not exist then and is deleted. For a `tags` snapshot, `put_back` rebuilds the file from its tags in the snapshot and its current audio. |
| `renames` | array | For a `renames` snapshot, each file renamed back first: `from` (its name now) and `to` (its name in the snapshot). Empty for other targets. |
| `result` | object | Only with `--apply`. `status` is `restored` or `declined`. On `restored`, `pre_restore` is the snapshot taken just before, so the restore can itself be undone. |
