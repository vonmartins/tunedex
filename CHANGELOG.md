# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Editing playlists from the command line: `tunedex playlist`, `crate`, `smartlist` and
  `folder`, each with `create`, `rename`, `move`, `delete` and `show`. Playlists also have
  `add`, `remove` and `reorder`, crates have `add` and `remove`, and smartlists have
  `rules`. Tracks are chosen with the options of `tunedex list`, and positions count from
  1. Each command is a plan, applied with `--apply` and undone from its snapshot. See
  [editing playlists](docs/guides/playlists.md).
- `tunedex show TRACK --artwork FILE` saves the track's cover to a new file.
- `tunedex waveforms` makes and caches the waveforms of the tracks, so that apps draw them
  at once. New JSON format `tunedex-waveforms`.
- `tunedex status` shows the Mixxx and beets libraries found in their default places,
  also as `locations` in its JSON.
- `tunedex list --offset N --limit N` lists one page of the tracks.
- `plan.playlists` in `tunedex rpc` edits the playlist tree: create, rename, move and
  delete folders, playlists and smartlists, add, remove and reorder entries, and set a
  smartlist's rules, as one plan with one snapshot. `library.playlist` gives one node
  with a smartlist's rules, also as `--where` expressions. Every node of the playlist
  tree now carries its `id`. Protocol 1.7.0. See
  [using tunedex from another program](docs/guides/from-another-program.md#planning-confirming-and-applying).
- Playlists by id and by entry: `--playlist` and the `playlists` filter of `tunedex rpc`
  also take a node's id, which reaches names that hold a `/`. Listing one playlist
  sorted by `position` gives a row per entry, a repeated track once per entry, and each
  row of `tunedex-tracks` now carries `position` (`null` in other listings). Playlist
  nodes carry `entries`, which counts repeats. Protocol 1.8.0.
- Crates: a kind of node that holds a set of tracks, each once, with no order of its
  own. Mixxx crates are imported and exported as crates; an M3U export writes a crate as
  a playlist, with a warning. `plan.playlists` creates crates, `add` skips the tracks a
  crate already holds, and `remove` takes a crate's `tracks`. `tunedex status` and
  `tunedex-status` count crates. Protocol 1.9.0.
- `tunedex values FIELD` and `library.values` in `tunedex rpc` list the values a field
  takes among the selected tracks, with how many tracks hold each, grouped as `--where`
  compares them. New JSON format `tunedex-values`.
- Library folders: `tunedex library add` and `remove` choose the music folders once, and
  `tunedex scan` with no folder scans them all in one plan, skipping (with a warning)
  any that is not on this computer now without marking its tracks missing.
  `library.folders` and `plan.folders` in `tunedex rpc` share them with apps, and
  `plan.scan` takes no `folder`. A scan now also recognizes a file moved in from another
  part of the library that is not scanned, when its old path is gone. Library schema
  version 12. See [scanning music folders](docs/guides/scan.md).
- Importing from Rekordbox (`tunedex import rekordbox XML`): the XML that Rekordbox
  exports is read without changing it. Tracks keep their tags, BPM, key (read from
  Rekordbox's alphanumeric or musical notation), rating, color, hot cues, memory cues,
  loops and beat grids; playlists and folders go into a `Rekordbox` folder. Grids that
  tunedex cannot hold are left out with a warning, and data tunedex has no field for is
  kept as unmapped data. `--find-in` imports a collection exported on another computer.
- `tunedex rpc`, for apps: one long-running process serves the library over JSON-RPC 2.0,
  one message per line on standard input and output. It browses with sorting and paging,
  gives each track's embedded cover from a cache in the home, and plans and applies every
  operation of the command line, each plan applied only when the app confirms it. Long
  operations report progress and can be cancelled, leaving everything as it was, and the
  library can be browsed meanwhile. Every message has a JSON Schema, shipped with tunedex.
- Timing correction: cue, loop and grid times are stored on each file's own timeline,
  and moved by the offset measured for each app when importing and exporting, so they
  stay on the beat in Mixxx and Rekordbox. MP3 with a LAME Info frame and MP3 without an
  Info frame are corrected; other cases are taken unchanged, and plans say how many
  tracks were corrected and why the others were not. Tracks now say which timeline
  their times are on. See the [timing guide](docs/guides/timing.md).
- `tunedex shift MS` moves the cues, loops and grid of the chosen tracks by a fixed
  number of milliseconds, with the filters of `tunedex list`. Apps can do the same
  with `plan.shift`.
- `tunedex list` searches (`--search`): every word must be in the title, artist, album,
  remixer, label, comment or file name, ignoring case and accents. It also takes
  conditions of which one must hold (`--any`), sources by name or kind (`--source mixxx`),
  and a sort (`--sort FIELD`, `--descending`), including a playlist's own order
  (`--sort position`). Its last line gives the total length.
- `library.tracks` takes the same new filters and sort, returns the total length of the
  selection (`duration_us`), and each track says whether its file is on this computer
  (`present`).
- `fix`, `enrich`, `write-tags`, `rename` and `shift` choose their tracks with every
  filter of `tunedex list`, and all of them take `--track` (an id or a file path) to act
  on chosen tracks only. `--under` still works, and without filters a plan still covers
  every track. Apps send the same filters, including `tracks`, to the matching `plan.*`
  methods and to `library.tracks`.
- `tunedex edit` sets fields (`--set FIELD=VALUE`, `--clear FIELD`) and adds or removes
  tags on the chosen tracks, the same on every track. Keys are read in Open Key or
  musical notation, and a value a field does not take stops the edit. It needs a
  selection and changes only the library. Apps use `plan.edit` (protocol 1.5.0). See the
  [editing guide](docs/guides/edit.md).
- Undo for apps: `library.snapshots` lists the snapshots, and `plan.restore` plans
  restoring one, applied with `plan.apply` like any plan. The restore takes a
  `pre-restore` snapshot first, so it can be undone too.
- `library.dupes` gives apps the duplicate groups, and `library.locations` where imports
  and exports read and write by default for Mixxx, Rekordbox, beets and M3U. The
  protocol is now version 1.3.0.
- Waveforms for apps: `track.waveform` gives a track's overview (1024 bins) or detail
  (150 bins per second), each bin its range and its low, mid and high energy, decoded on
  the file's own timeline so it lines up with cues, and cached in the home. It needs the
  optional `tunedex[waveforms]` group (PyAV and numpy); without it the method is not
  offered. The protocol is now version 1.4.0.
- Each track keeps its enrich state: what `tunedex enrich` found the last time it tried
  the track (`recognized`, `not_recognized`, `not_in_musicbrainz`, `ambiguous`,
  `rejected`, `id_conflict` or `failed`), when, and the AcoustID and MusicBrainz ids it
  found. Applying an enrich plan records it for every tried track, also those whose tags
  do not change, and the plan lists each new or changed state. Fingerprints stay in the
  cache. Filter with `--where enrich=not_recognized`, or `enrich=` for tracks never tried;
  `tunedex show` and the track documents include it. The library database moves to
  schema version 9, after a backup. The protocol is now version 1.6.0. See the
  [enrich guide](docs/guides/enrich.md#enrich-state).
- `tunedex organize` moves every track's file into the main library folder, or `--to` a
  folder, at a path from its tags, by default `{genre|Unsorted}/{artist} - {title}`. It
  creates the folders it needs and removes the ones left empty inside the library
  folders. Between drives a file is copied and checked by SHA-256 before the original
  goes. With `--clean`, files of the library folders that are neither audio nor
  playlists go to the system trash. The pattern can come from the `organize` section of
  the rules file. Undo with a restore of the `renames` snapshot. `plan.organize` in
  `tunedex rpc`. Protocol 1.10.0. See [organizing files](docs/guides/organize.md).
- `organize` moves a track its pattern cannot name (a field with no value and no
  fallback, or an empty name) to an `Unsorted` folder of the destination, under its file
  name, instead of skipping it. `--unsorted NAME` or `unsorted` in the rules file's
  `organize` section names the folder; `""` skips such tracks. `plan.organize` takes
  `unsorted`. Protocol 1.12.0.
- A main library folder: the first one added, or the one `tunedex library main PATH`
  chooses. `library.folders` gives `main`, and `plan.folders` takes `main`. The library
  database moves to schema version 13, after a backup.
- Fallbacks in patterns: `{genre|Unsorted}` writes `Unsorted` for a track with no genre,
  in `rename` and `organize`.

### Changed

- `date_added` keeps the moment a track entered the library, in UTC
  (`2026-12-12T18:04:31+00:00`), not just the day, so sorting by it puts the last tracks
  added first even within a day. A scan records the moment of the scan; Mixxx and beets
  imports keep their time; Rekordbox, which only has a day, gives midnight UTC. Stored
  days become midnight UTC, in the library and in import merge bases, so the next Mixxx
  import takes Mixxx's time without a conflict. A day in `--where` and in rules, such as
  `date_added>=2026-11-12`, compares by whole day, for `date_added` and `last_played`.
  The library database moves to schema version 14, after a backup. Protocol 1.11.0.

- **Breaking:** imported playlists are now tunedex's own. The first import from Mixxx
  or Rekordbox copies their playlists, crates and folders into a `Mixxx` or `Rekordbox`
  folder that you can edit like any other; later imports never change or remove a copy,
  copy only playlists created in the app since, and do not bring back copies you
  deleted. Exports to Mixxx send each copy back to its playlist or crate wherever it is,
  renaming it when you renamed the copy, and link every playlist they write so imports
  do not copy it back. Existing `Mixxx` and `Rekordbox` folders are kept and linked by
  the next import or export. The library database moves to schema version 10, after a
  backup. See [importing from Mixxx](docs/guides/import-mixxx.md#playlists-and-crates).
- **Breaking:** exports to Mixxx write each list as its own kind: crates as Mixxx crates
  and playlists as Mixxx playlists, wherever they are. A playlist inside the copy of
  `Mixxx/Crates` is no longer written as a crate. Upgrading the library (schema version
  11, after a backup) turns the copies of Mixxx crates, and the playlists made inside
  the copy of `Crates`, into crates without repeated tracks, so they export as before.
- Importing from Mixxx now moves cue, loop and grid times of MP3 with a LAME Info frame
  25 ms earlier (1105 samples), onto the file's timeline. Libraries from earlier
  versions keep their times until the next import from Mixxx, and exports to Mixxx
  write them unchanged.

### Fixed

- Moving a playlist, crate, smartlist or folder to another place in its own folder
  planned nothing, so the move was lost. The plan now lists it, with `moved` in its
  entry. Protocol 1.13.0.
- Exporting to Mixxx a beat grid read from Rekordbox no longer adds a beat just before
  each of its markers, which Mixxx showed as tempo changes. Markers that only continue
  the grid before them become one constant grid.

## [0.1.0] - 2026-10-31

The first release. tunedex scans your music folder and imports Mixxx and beets
libraries read-only, cleans tags with bundled fixes and your own rules, takes tags from
MusicBrainz, merges duplicates, writes the clean tags back into your files, renames them,
and exports playlists to Mixxx and M3U. Every write is planned first and covered by a
snapshot you can restore.

### Added

- Writing tags to files (`tunedex write-tags`): the library's title, artist, album,
  album artist, genre, year, track and disc number, BPM, key, composer, remixer, label,
  comment, grouping and lyricist go into the files whose tags differ, as ID3v2.3 for
  MP3, WAV and AIFF and Vorbis comments for FLAC. Cover art and every other tag are kept,
  and the audio is checked unchanged before each file is replaced. Files changed since
  the last scan are skipped. The `tags` snapshot holds only the bytes outside the audio
  and restores each file byte for byte. The plan JSON lists the files in `tags`, with
  `snapshot_bytes`.
- Renaming files from their tags (`tunedex rename`): a pattern such as
  `{artist} - {title}{ (remixer remix)}`, from `--pattern` or the `rename` section of the
  rules file, gives each file a new name in its folder, safe on every system. Names
  already taken are skipped, the library follows the new names, the plan warns about
  apps that still list the old ones, and the `renames` snapshot renames them back. The
  plan result has `files_renamed`, and the restore JSON lists `renames`.
- Two fixes: `split_artist_title` (`Sam Paganini - Galaxy` in the title, no artist) and
  `remove_itunes_data` (iTunes volume data in the comment). `title_from_file_name` restores
  titles cut at 30 characters, `remove_leading_number` removes store ids, `remove_urls`
  removes a domain at the end, and `extract_featured` takes `feat` without a period.
- `--no-color` is also accepted after the command name.

- A documentation site at <https://vonmartins.github.io/tunedex/>: install, a
  tutorial, guides, the reference of every command, JSON format, error code and Python
  name, and explanations of how tunedex works. The README is now a short overview.
- Browsing the library: `tunedex status` (summary), `tunedex list` (tracks, filtered with
  `--where "FIELD OP VALUE"`, `--under`, `--playlist` and `--missing`), `tunedex show
  TRACK` (one track, by path or id) and `tunedex playlists` (the tree with track counts),
  all with `--json`. They never write.
- `--under FOLDER` on `fix` and `dupes`, `--skip` and `--ignore` on `dupes --merge`, and
  a repeatable `fix --only`.
- With `--json`, errors are printed as a JSON document with a stable `code`.
- A Python API: `tunedex.open_library()` opens the library of the command line's home, and
  `tunedex` exports the stable names.
- Help texts in one format, with an example per command, grouped in the root help, which
  also states the dry-run rule and the exit codes (0, 1 and 2).
- Colored output in terminals (plan changes by kind, warnings, errors, headers), off when
  the output is not a terminal, with `--no-color` or with `NO_COLOR`; `FORCE_COLOR`
  turns it on. Color never changes the text. Plans show each field's value before in
  red and after in green; `tunedex list` and `tunedex show` color keys by their place on
  the key wheel (in terminals with 256 colors or more). `tunedex dupes`, `tunedex snapshot
  list` and `tunedex status` print aligned columns, aligned by screen width so titles with
  wide characters no longer shift them.
- Progress displays on standard error in terminals: a spinner with the files found
  while walking folders, and a bar for `tunedex enrich`.

- Merging duplicates (`tunedex dupes`): tracks that are the same song (same MusicBrainz
  recording, or same normalized artist and title with lengths within 3 seconds; versions
  stay apart) are reported with their format, bitrate, cues and playlists and a
  suggested track to keep. `--merge` asks group by group, then plans one merge: the kept
  track inherits empty fields, cues, playlist entries, plays and tags, and the other
  files go to the system trash (`--keep-files` to keep them). Merges and groups marked
  as not duplicates are remembered (schema version 7), so imports and scans do not bring
  them back. Plans can now move audio files to the trash; the plan JSON is version 3,
  with the `merged` track change, `merged_into` and `trash`.
- Enriching tags (`tunedex enrich`): tracks are fingerprinted with `fpcalc`, recognized
  by AcoustID and tagged from MusicBrainz (title, artist, remixer, album, dates, label,
  track and disc numbers; the genre only when empty), through a plan where each change
  is marked `musicbrainz`. The first run normalizes; later runs keep edits made in
  tunedex. Ambiguous, unknown and disagreeing tracks are reported, never guessed.
  Answers are cached in the tunedex home (`--refresh` asks again), `--under FOLDER`
  limits the run, and no other command uses the network.
- Cleaning tags (`tunedex fix`): ten bundled fixes (URLs, video ids, mojibake and HTML
  entities, full-width and odd characters, underscores, leading numbers, featured
  artists, remixers, titles from file names, and an opt-in case fix), tested against
  per-fix tables, a clean corpus of about 400 titles in many genres and scripts, and
  properties such as idempotence. A YAML rules file tunes or disables fixes and adds
  rules made of conditions (shared with smartlists) and `replace` or `set` actions.
  Each planned change names the fix or rule that made it (`by` in the plan JSON).
- Relocating tracks (`tunedex relocate FOLDER`): tracks whose files are not on this
  computer are matched by file name under a folder (the same trailing folders win; ties
  without a recorded size are reported, never guessed) and get their new paths through a
  plan. Only the path changes, so links to beets and Mixxx items keep working.
  Imports take `--find-in FOLDER` to import only the tracks found there, and folder
  walks show their progress on standard error in terminals.
- beets libraries (`tunedex import beets`): every item's tags, keys in Open Key or
  musical notation, MusicBrainz and Discogs ids and flexible attributes, from both the
  older schema and beets 2.14's list fields and relative paths. Read only; beets is not
  a dependency. Imports now link tracks to their source items (schema version 6) and
  match by that link before the path, warn about tracks whose files are not on this
  computer, and create no folder for sources without playlists.

- Exports to Mixxx (`tunedex export mixxx`): track metadata, keys, cues, loops, beat
  grids, new tracks, playlists and crates are written into Mixxx 2.5 databases by
  editing a copy and replacing the file atomically, with everything tunedex does not
  model kept. Writing is refused while Mixxx runs. Exports to targets that hold a
  collection merge three ways and keep fields edited in the target, reporting
  conflicts; the values written become the merge base, so importing right after an
  export changes nothing. Playlists tunedex creates in Mixxx are not imported back as
  copies (schema version 5 records where each exported node lives in its target).
  Snapshots of export targets are exact byte copies.
- Mixxx adapter (read only): reads Mixxx 2.5 library databases (schema 39) from a
  consistent in-memory copy, with tracks, keys, hot cues, main cue, loops, beat grids
  (constant grids and beat maps), playlists and crates; Auto DJ and history are left out.
- Imports into the library (`tunedex import mixxx`): tracks matched by path, a three-way
  merge per source that keeps edits made in tunedex and reports conflicts, and the
  source's playlists in a folder of its own that re-imports replace with stable ids.
  The store keeps per-source merge bases (schema version 4).
- Plan/apply engine: the only write path. Plans list every change with before and
  after values (tracks, playlists, files, losses, warnings and conflicts) as text or
  versioned JSON. Applying needs a confirmation, refuses targets changed since the
  plan, snapshots first, writes files atomically and restores the target
  automatically on failure. Exports can write all playlists, selected ones or only
  those modified since the last export to the same target; nothing is ever deleted
  from a target. The store gains a revision counter and per-target sync state
  (schema version 3).
- Commands `tunedex scan`, `tunedex export m3u`, `tunedex snapshot list` and `tunedex
  snapshot restore`, dry-run by default with `--apply`, `--yes` and `--json`, and a
  `--home` directory (or `TUNEDEX_HOME`) for the library and snapshots.
- Folder scan: reads MP3, FLAC, WAV, AIFF, M4A and OGG tags and properties with
  mutagen into scan plans, with incremental rescans, move detection that keeps cues
  and playlists, missing-file marking, a three-way merge that keeps edits made in
  tunedex, and non-UTF-8 file names skipped with a warning. The store keeps per-track
  file state (schema version 2) and applies scan plans atomically.
- Adapter contract: declared capabilities, read-only reading, write plans with full
  file contents, base hashes and aggregated losses, path mapping between machines,
  and an adapter registry.
- M3U/M3U8 adapter: reads playlist files and folder trees (relative and absolute
  entries, `file://` URIs, legacy encodings, unknown directives kept) and plans UTF-8
  `.m3u8` files with absolute or relative paths and folders as directories.
- Snapshots: hash-verified copies of the files an operation writes, with listing,
  verified and reversible restore (rolled back if it fails midway), consistent copies
  of SQLite databases, and per-target retention of the last 10 snapshots by default.
- Canonical library model: tracks with cues, loops, beatgrids and tags, a playlist
  tree of folders, playlists and smartlists, stable track identifiers, normalized
  paths, integer microsecond times, musical keys in Open Key and musical notation,
  and per-format `unmapped` data for lossless round-trips.
- SQLite library store with a documented schema, track and playlist operations,
  versioned migrations with a backup before each upgrade, and refusal of files from
  other applications or newer releases.
- Project bootstrap: Python package `tunedex` managed with uv, placeholder `tunedex`
  command (`--version`, `--help`), ruff, pyright, pytest + hypothesis,
  pre-commit hooks and CI on Linux, macOS and Windows.

### Fixed

- iTunes data in ID3 comment frames (`iTunNORM`, `iTunSMPB`) is no longer read as the
  track's comment.
- A scan no longer fails when two file names differ only in their Unicode form; the second
  is skipped with a warning.
- Track number, disc number, year and BPM 0 are read as empty, without warnings.
- `enrich` no longer takes a recording that does not fit the track's own artist or title;
  it reports it instead.
- `underscores_to_spaces` no longer breaks URLs into words.

### Changed

- **Breaking:** `tunedex snapshot restore TARGET ID` shows what it would restore and
  writes nothing without `--apply`, like the other commands. It also accepts `--json`.
- Every path argument and option expands `~`. A folder that does not exist is reported
  as such by every command.
- `tunedex list` shows paths relative to the folder all the listed tracks share, named on
  the last line (`46 tracks in ~/Music/`); `--json` keeps the full paths.
- BPM is shown with at most two decimals and no trailing zeros (`128`, `127.5`) in every
  command; `tunedex list` showed `128.0`.

- Plan JSON version 2: track changes and conflicts name the track under `name`
  (was `label`, easy to confuse with the record label), and added tracks list every
  field they bring.

[Unreleased]: https://github.com/vonmartins/tunedex/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/vonmartins/tunedex/releases/tag/v0.1.0
