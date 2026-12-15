# Protocol

The methods and notifications of
[`tunedex rpc`](../guides/from-another-program.md#with-tunedex-rpc),
protocol version **1.12.0**. This page is generated from the JSON Schemas
that ship with tunedex; `rpc.schema` returns the same schemas. Every request may also
fail with the protocol's own errors: parse error, invalid request, method not found,
invalid params, handshake required and internal error (see
[Errors](errors.md#tunedex-rpc-errors)).

Parameters not listed are refused. Results can gain fields in later minor versions:
ignore the ones you do not know. Documents such as `tunedex-plan` are described in
[JSON formats](json.md).

## Methods

### `rpc.hello`

Start the session: required before any other method.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `protocol` | string | yes | The protocol major version the client speaks, such as "1". |

**Result**

The server's protocol version (MAJOR.MINOR.PATCH), the tunedex version, the home, and what it offers.

| Name | Type | Required | Meaning |
|---|---|---|---|
| `protocol` | string | yes | The server's protocol version, MAJOR.MINOR.PATCH. |
| `tunedex` | string | yes | The tunedex version. |
| `home` | string | yes | The home the server serves. |
| `library_exists` | boolean | yes | Whether the home has a library yet. |
| `methods` | array of string | yes | Every method the server offers. |
| `notifications` | array of string | yes | Every notification of the protocol. |

**Errors:** unsupported protocol (`-32003`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "rpc.hello", "params": {"protocol": "1"}}
```

### `rpc.schema`

The JSON Schemas of a method or notification.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `method` | string | yes | A method or notification name. |

**Result**

The JSON Schemas of the method's params and result (none for notifications), and defs.json, which they reference.

| Name | Type | Required | Meaning |
|---|---|---|---|
| `params` | object | yes | The schema of the params. |
| `result` | object | no | The schema of the result; absent for notifications. |
| `defs` | object | yes | defs.json, which both reference. |

**Errors:** invalid params (`-32602`) for a name the server does not know.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "rpc.schema", "params": {"method": "library.tracks"}}
```

### `library.status`

The status summary: the tunedex-status document.

**Parameters**

None.

**Result**

The [`tunedex-status`](json.md#tunedex-status) document.

**Errors:** none beyond the protocol's.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "library.status", "params": {}}
```

### `library.revision`

The library's revision; it grows with every change. Poll it to know when to read again.

**Parameters**

None.

**Result**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `revision` | integer | yes | The current revision. |

**Errors:** none beyond the protocol's.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "library.revision", "params": {}}
```

### `library.playlists`

The playlist tree, depth first: the tunedex-playlists document.

**Parameters**

None.

**Result**

The [`tunedex-playlists`](json.md#tunedex-playlists) document.

**Errors:** none beyond the protocol's.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "library.playlists", "params": {}}
```

### `library.tracks`

A page of tracks, filtered and sorted.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `tracks` | array of string | no | Only these tracks, by id or by the path of the file. Not empty. |
| `where` | array of string | no | Where expressions that must all hold, such as "bpm>=125". |
| `any` | array of string | no | Where expressions of which at least one must hold, such as "artist=". |
| `search` | string | no | Words that must each be in the title, artist, album, remixer, label, comment or file name, ignoring case and accents. |
| `under` | string | no | Only tracks under this folder. |
| `playlists` | array of string | no | Only tracks of these playlists or folders, by path such as "Sets/Friday". |
| `sources` | array of string | no | Only tracks linked to these sources, by name such as "mixxx-1a2b3c4d5e6f" or by kind such as "mixxx". |
| `missing` | boolean | no | Only tracks whose file is not on this computer. |
| `sort` | object | no | The order; by default artist, title, path. |
| `sort.field` | string | yes | A track field, as in where expressions, or position for the order of the one playlist selected. |
| `sort.descending` | boolean | no | Largest first. Tracks without a value come last either way. |
| `offset` | integer (at least 0) | no | Position of the first track of the page, from 0. |
| `limit` | integer (at least 1, at most 5000) | no | Tracks in the page; 500 by default. |

**Result**

A page of the tunedex-tracks document, and how many tracks are selected in all.

The [`tunedex-tracks`](json.md#tunedex-tracks) document.

With these fields too:

| Name | Type | Required | Meaning |
|---|---|---|---|
| `total` | integer | yes | How many tracks the filters select, before paging. |
| `duration_us` | integer | yes | The summed length of the selected tracks before paging, in microseconds; tracks of unknown length count as 0. |
| `offset` | integer | yes | The page's offset, as asked. |

**Errors:** operation failed (`-32001`) with `not_found` (such as an unknown track in `tracks`), `invalid_rule` or `unknown_playlist`.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "library.tracks", "params": {"where": ["genre=Techno", "bpm>=125"], "search": "rodhad", "sort": {"field": "bpm", "descending": true}, "offset": 0, "limit": 100}}
```

### `library.track`

One track with its playlists and sources: the tunedex-track document.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `track` | string | yes | The track's id or the path of its file. |

**Result**

The [`tunedex-track`](json.md#tunedex-track) document.

**Errors:** operation failed (`-32001`) with `not_found`.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "library.track", "params": {"track": "/home/me/Music/techno/a.flac"}}
```

### `library.playlist`

One folder, playlist or smartlist, with a smartlist's rules: the tunedex-playlist document.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `playlist` | string | yes | A node's id, or its path such as Sets/Friday. |

**Result**

The [`tunedex-playlist`](json.md#tunedex-playlist) document.

**Errors:** operation failed (`-32001`) with `unknown_playlist` for an unknown node.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "library.playlist", "params": {"playlist": "Sets/Peak time"}}
```

### `track.artwork`

The track's embedded cover, extracted into the home's artwork cache.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `track` | string | yes | The track's id or the path of its file. |

**Result**

The cached cover image, or all null when the file has no picture or is missing.

| Name | Type | Required | Meaning |
|---|---|---|---|
| `path` | string or null | yes | The image file in the home's artwork cache; it never changes while it exists. |
| `media_type` | `"image/jpeg"` \| `"image/png"` \| `"image/gif"` \| `"image/webp"` or null | yes | The kind of image, from its bytes. |
| `width` | integer or null | yes | Width in pixels, when the image header gives it. |
| `height` | integer or null | yes | Height in pixels, when the image header gives it. |

**Errors:** operation failed (`-32001`) with `not_found` for an unknown track.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "track.artwork", "params": {"track": "5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"}}
```

### `library.snapshots`

The snapshots, newest first within each target: the tunedex-snapshots document.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `target` | string | no | Only this target's snapshots, such as library. |

**Result**

The [`tunedex-snapshots`](json.md#tunedex-snapshots) document.

**Errors:** none beyond the protocol's.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "library.snapshots", "params": {"target": "library"}}
```

### `library.dupes`

The duplicate groups, the suggested track first: the tunedex-dupes document.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `under` | string | no | Only the groups with a track under this folder. |

**Result**

The [`tunedex-dupes`](json.md#tunedex-dupes) document.

**Errors:** none beyond the protocol's.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "library.dupes", "params": {"under": "/home/me/Music/new"}}
```

### `library.locations`

Where plans read and write for each app when no location is given.

**Parameters**

None.

**Result**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `locations` | array of object | yes |  |

**Errors:** none beyond the protocol's.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "library.locations", "params": {}}
```

### `library.folders`

The library folders, in the order they were added.

**Parameters**

None.

**Result**

The [`tunedex-folders`](json.md#tunedex-folders) document.

**Errors:** none beyond the protocol's.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "library.folders", "params": {}}
```

### `library.values`

The distinct values of one track field among the selected tracks, most held first, grouped as where compares them: field=value selects count tracks.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `field` | string | yes | A field, as where names it, such as genre. |
| `tracks` | array of string | no | Only these tracks, by id or by the path of the file. Not empty. |
| `where` | array of string | no | Where expressions that must all hold, such as "bpm>=125". |
| `any` | array of string | no | Where expressions of which at least one must hold, such as "artist=". |
| `search` | string | no | Words that must each be in the title, artist, album, remixer, label, comment or file name, ignoring case and accents. |
| `under` | string | no | Only tracks under this folder. |
| `playlists` | array of string | no | Only tracks of these playlists or folders, by path such as "Sets/Friday". |
| `sources` | array of string | no | Only tracks linked to these sources, by name such as "mixxx-1a2b3c4d5e6f" or by kind such as "mixxx". |
| `missing` | boolean | no | Only tracks whose file is not on this computer. |
| `limit` | integer (at least 1) | no | Only this many values, the most held first. |

**Result**

The [`tunedex-values`](json.md#tunedex-values) document.

With these fields too:

| Name | Type | Required | Meaning |
|---|---|---|---|
| `total` | integer | yes | The number of distinct values before limit. |
| `empty` | integer | yes | Selected tracks without a value. |

**Errors:** operation failed (`-32001`) with `invalid_argument` for a field where does not know, and the codes of library.tracks.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "library.values", "params": {"field": "genre", "playlists": ["Sets/Friday"], "limit": 20}}
```

### `plan.scan`

Plan bringing the library in line with a music folder, or with every library folder (tunedex scan).

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `folder` | string | no | The music folder; every library folder when left out. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with `not_found` for a folder that does not exist, and `invalid_argument` with no folder on a library without library folders; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.scan", "params": {"folder": "/home/me/Music/new"}}
```

### `plan.import`

Plan importing another app's library (tunedex import).

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `source` | `"mixxx"` \| `"rekordbox"` \| `"beets"` | yes | The app to import from. |
| `location` | string | no | Mixxx: mixxxdb.sqlite or its folder; Rekordbox: the XML export (required); beets: its library.db. Default: the app's own. |
| `find_in` | string | no | Look for missing files in this folder; only the found tracks are imported. |
| `music_dir` | string | no | beets only: its music folder, for relative paths. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with the codes of the matching command, such as `not_found`; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.import", "params": {"source": "rekordbox", "location": "/home/me/rekordbox.xml"}}
```

### `plan.fix`

Plan cleaning tags with fixes and rules (tunedex fix); with no filter, of every track.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `rules` | string | no | A rules file. Default: rules.yaml in the home, else the bundled fixes. |
| `only` | array of string | no | Only these fix or rule ids. |
| `tracks` | array of string | no | Only these tracks, by id or by the path of the file. Not empty. |
| `where` | array of string | no | Where expressions that must all hold, such as "bpm>=125". |
| `any` | array of string | no | Where expressions of which at least one must hold, such as "artist=". |
| `search` | string | no | Words that must each be in the title, artist, album, remixer, label, comment or file name, ignoring case and accents. |
| `under` | string | no | Only tracks under this folder. |
| `playlists` | array of string | no | Only tracks of these playlists or folders, by path such as "Sets/Friday". |
| `sources` | array of string | no | Only tracks linked to these sources, by name such as "mixxx-1a2b3c4d5e6f" or by kind such as "mixxx". |
| `missing` | boolean | no | Only tracks whose file is not on this computer. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with the codes of the matching command, such as `not_found`; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.fix", "params": {"only": ["remove_urls"], "playlists": ["Inbox"]}}
```

### `plan.merge`

Plan merging duplicates (tunedex dupes --merge).

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `keep` | array of string | no | Keep these tracks in their groups. |
| `skip` | array of string | no | Leave the groups of these tracks unmerged. |
| `ignore` | array of string | no | Mark the groups of these tracks as not duplicates. |
| `keep_files` | boolean | no | Move no file to the trash. |
| `under` | string | no | Only the groups with a track under this folder. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with the codes of the matching command, such as `not_found`; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.merge", "params": {"keep": ["/home/me/Music/a.flac"], "keep_files": false}}
```

### `plan.shift`

Plan moving the cue, loop and grid times of the selected tracks; with no filter, of every track (tunedex shift).

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `ms` | number (at least -1000, at most 1000) | yes | Milliseconds to move the times by: positive is later, negative earlier. Up to three decimals, and not zero. |
| `tracks` | array of string | no | Only these tracks, by id or by the path of the file. Not empty. |
| `where` | array of string | no | Where expressions that must all hold, such as "bpm>=125". |
| `any` | array of string | no | Where expressions of which at least one must hold, such as "artist=". |
| `search` | string | no | Words that must each be in the title, artist, album, remixer, label, comment or file name, ignoring case and accents. |
| `under` | string | no | Only tracks under this folder. |
| `playlists` | array of string | no | Only tracks of these playlists or folders, by path such as "Sets/Friday". |
| `sources` | array of string | no | Only tracks linked to these sources, by name such as "mixxx-1a2b3c4d5e6f" or by kind such as "mixxx". |
| `missing` | boolean | no | Only tracks whose file is not on this computer. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with the codes of the matching command, such as `not_found`; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.shift", "params": {"ms": -26, "playlists": ["Techno/Peak"]}}
```

### `plan.relocate`

Plan new paths for tracks whose files moved (tunedex relocate).

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `folder` | string | yes | Where to look for the missing files. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with the codes of the matching command, such as `not_found`; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.relocate", "params": {"folder": "/media/disk/Music"}}
```

### `plan.enrich`

Plan tags from MusicBrainz (tunedex enrich); with no filter, for every track. Uses the network.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `tracks` | array of string | no | Only these tracks, by id or by the path of the file. Not empty. |
| `where` | array of string | no | Where expressions that must all hold, such as "bpm>=125". |
| `any` | array of string | no | Where expressions of which at least one must hold, such as "artist=". |
| `search` | string | no | Words that must each be in the title, artist, album, remixer, label, comment or file name, ignoring case and accents. |
| `under` | string | no | Only tracks under this folder. |
| `playlists` | array of string | no | Only tracks of these playlists or folders, by path such as "Sets/Friday". |
| `sources` | array of string | no | Only tracks linked to these sources, by name such as "mixxx-1a2b3c4d5e6f" or by kind such as "mixxx". |
| `missing` | boolean | no | Only tracks whose file is not on this computer. |
| `refresh` | boolean | no | Ask the services again, ignoring the cache. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with the codes of the matching command, such as `not_found`; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.enrich", "params": {"under": "/home/me/Music/new"}}
```

### `plan.export`

Plan writing the library to another app (tunedex export).

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `target` | `"m3u"` \| `"mixxx"` | yes | The format or app to export to. |
| `location` | string | no | M3U: the folder (required); Mixxx: mixxxdb.sqlite or its folder, default Mixxx's own. |
| `playlists` | array of string | no | Only these playlists or folders. |
| `modified_only` | boolean | no | Only playlists changed since the last export there. |
| `relative_paths` | boolean | no | M3U only: track paths relative to each playlist file. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with the codes of the matching command, such as `not_found`; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.export", "params": {"target": "mixxx", "modified_only": true}}
```

### `plan.write_tags`

Plan writing the library's tags into the audio files (tunedex write-tags); with no filter, of every track.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `tracks` | array of string | no | Only these tracks, by id or by the path of the file. Not empty. |
| `where` | array of string | no | Where expressions that must all hold, such as "bpm>=125". |
| `any` | array of string | no | Where expressions of which at least one must hold, such as "artist=". |
| `search` | string | no | Words that must each be in the title, artist, album, remixer, label, comment or file name, ignoring case and accents. |
| `under` | string | no | Only tracks under this folder. |
| `playlists` | array of string | no | Only tracks of these playlists or folders, by path such as "Sets/Friday". |
| `sources` | array of string | no | Only tracks linked to these sources, by name such as "mixxx-1a2b3c4d5e6f" or by kind such as "mixxx". |
| `missing` | boolean | no | Only tracks whose file is not on this computer. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with the codes of the matching command, such as `not_found`; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.write_tags", "params": {"tracks": ["5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"]}}
```

### `plan.rename`

Plan renaming files from their tags (tunedex rename); with no filter, of every track.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `pattern` | string | no | A file name pattern. Default: the rules file's, else "{artist} - {title}". |
| `tracks` | array of string | no | Only these tracks, by id or by the path of the file. Not empty. |
| `where` | array of string | no | Where expressions that must all hold, such as "bpm>=125". |
| `any` | array of string | no | Where expressions of which at least one must hold, such as "artist=". |
| `search` | string | no | Words that must each be in the title, artist, album, remixer, label, comment or file name, ignoring case and accents. |
| `under` | string | no | Only tracks under this folder. |
| `playlists` | array of string | no | Only tracks of these playlists or folders, by path such as "Sets/Friday". |
| `sources` | array of string | no | Only tracks linked to these sources, by name such as "mixxx-1a2b3c4d5e6f" or by kind such as "mixxx". |
| `missing` | boolean | no | Only tracks whose file is not on this computer. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with the codes of the matching command, such as `not_found`; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.rename", "params": {"pattern": "{artist} - {title}"}}
```

### `plan.organize`

Plan moving the tracks' files into one folder at paths from their tags (tunedex organize); with no filter, of every track.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `pattern` | string | no | A path pattern, folders separated by /. Default: the rules file's, else "{genre|Unsorted}/{artist} - {title}". |
| `to` | string | no | The folder to move the files into. Default: the main library folder. |
| `unsorted` | string | no | The folder of the destination for the tracks the pattern cannot name (a field with no value and no fallback, or an empty name); they keep their file name. "" skips them instead. Default: the rules file's, else "Unsorted". |
| `clean` | boolean | no | Also trash the files of the library folders that are neither audio nor playlists. A restore does not bring them back. Default: false. |
| `tracks` | array of string | no | Only these tracks, by id or by the path of the file. Not empty. |
| `where` | array of string | no | Where expressions that must all hold, such as "bpm>=125". |
| `any` | array of string | no | Where expressions of which at least one must hold, such as "artist=". |
| `search` | string | no | Words that must each be in the title, artist, album, remixer, label, comment or file name, ignoring case and accents. |
| `under` | string | no | Only tracks under this folder. |
| `playlists` | array of string | no | Only tracks of these playlists or folders, by path such as "Sets/Friday". |
| `sources` | array of string | no | Only tracks linked to these sources, by name such as "mixxx-1a2b3c4d5e6f" or by kind such as "mixxx". |
| `missing` | boolean | no | Only tracks whose file is not on this computer. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with the codes of the matching command, such as `not_found`; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.organize", "params": {"pattern": "{genre|Unsorted}/{artist} - {title}", "clean": true}}
```

### `plan.edit`

Plan editing the selected tracks by hand (tunedex edit): the same values on every track. Needs at least one filter, and changes only the library.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `tracks` | array of string | no | Only these tracks, by id or by the path of the file. Not empty. |
| `where` | array of string | no | Where expressions that must all hold, such as "bpm>=125". |
| `any` | array of string | no | Where expressions of which at least one must hold, such as "artist=". |
| `search` | string | no | Words that must each be in the title, artist, album, remixer, label, comment or file name, ignoring case and accents. |
| `under` | string | no | Only tracks under this folder. |
| `playlists` | array of string | no | Only tracks of these playlists or folders, by path such as "Sets/Friday". |
| `sources` | array of string | no | Only tracks linked to these sources, by name such as "mixxx-1a2b3c4d5e6f" or by kind such as "mixxx". |
| `missing` | boolean | no | Only tracks whose file is not on this computer. |
| `set` | object | no | The fields to set on every selected track; null clears a field. |
| `set.title` | string or null | no |  |
| `set.artist` | string or null | no |  |
| `set.album` | string or null | no |  |
| `set.album_artist` | string or null | no |  |
| `set.original_artist` | string or null | no |  |
| `set.genre` | string or null | no |  |
| `set.comment` | string or null | no |  |
| `set.grouping` | string or null | no |  |
| `set.composer` | string or null | no |  |
| `set.producer` | string or null | no |  |
| `set.lyricist` | string or null | no |  |
| `set.remixer` | string or null | no |  |
| `set.mix` | string or null | no |  |
| `set.label` | string or null | no |  |
| `set.extra1` | string or null | no |  |
| `set.extra2` | string or null | no |  |
| `set.year` | integer or null | no |  |
| `set.track_number` | integer or null | no |  |
| `set.disc_number` | integer or null | no |  |
| `set.bpm` | number or null | no |  |
| `set.key` | string or null | no | A key in Open Key or musical notation, such as "1m" or "Am". |
| `set.energy` | integer or null | no |  |
| `set.rating` | integer or null | no |  |
| `set.color` | string or null | no | A color such as "#FF0000". |
| `add_tags` | array of string | no | Tags to add to every selected track that lacks them. |
| `remove_tags` | array of string | no | Tags to remove from every selected track that has them. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with `invalid_argument` for no filter, a field that cannot be edited, a value it does not take or nothing to change, and the codes of library.tracks; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.edit", "params": {"tracks": ["5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"], "set": {"genre": "Techno", "year": 2024, "comment": null}, "add_tags": ["peak"]}}
```

### `plan.playlists`

Plan edits of the playlist tree: create, add, remove, reorder, rename, move, delete and rules, as one change with one snapshot. Errors name the operation by its index.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `operations` | array of object | yes | The edits, run in order, each on the tree the earlier ones leave. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with `unknown_playlist` for an unknown node, `not_found` for an unknown track, and `invalid_argument` for an operation that does not fit its node, such as tracks added to a folder, a folder moved into itself, an empty name, an entry position out of range or a rule the where language refuses; each names the operation by its index, and nothing is planned; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.playlists", "params": {"operations": [{"op": "create", "kind": "playlist", "name": "Sunday", "parent": "Sets"}, {"op": "add", "playlist": "Sets/Sunday", "tracks": ["5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"], "unique": true}, {"op": "reorder", "playlist": "Sets/Friday", "positions": [3, 4], "to": 0}, {"op": "remove", "playlist": "Crates/Techno", "tracks": ["5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"]}, {"op": "rules", "smartlist": "Sets/Peak time", "rules": ["bpm>=128", "energy>=7"]}]}}
```

### `plan.folders`

Plan adding and removing library folders, and choosing the main one. Give at least one folder.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `add` | array of string | no | Folders to add; one holding library folders replaces them. |
| `remove` | array of string | no | Library folders to remove. Their tracks stay. |
| `main` | string | no | The library folder to make main, listed or added in this plan. |

**Result**

A `planned` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with `not_found` for a folder to add that does not exist, and `invalid_argument` for no folder, a folder already listed or inside a listed one, or one to remove that is not listed.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.folders", "params": {"add": ["/home/me/Music"], "remove": ["/media/old/Music"]}}
```

### `plan.restore`

Plan putting a target's files back as they were in a snapshot (tunedex snapshot restore). Applying it takes a pre-restore snapshot first, named in the apply result, so it can be undone the same way.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `target` | string | yes | The snapshot's target, such as library. |
| `snapshot` | string | yes | The snapshot's id, as library.snapshots or an apply result gives it. |

**Result**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `plan_id` | string | yes | The id to give plan.apply. |
| `restore` | object | yes | What the restore puts back, removes and renames back: the tunedex-restore document without result. |
| `restore.format` | `"tunedex-restore"` | yes |  |
| `restore.version` | `1` | yes |  |
| `restore.target` | string | yes |  |
| `restore.snapshot` | string | yes |  |
| `restore.files` | array of object | yes |  |
| `restore.renames` | array of object | yes |  |

**Errors:** operation failed (`-32001`) with `snapshot_error` for an unknown target or snapshot.

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.restore", "params": {"target": "library", "snapshot": "000003-20261207T101500Z"}}
```

### `plan.apply`

Apply a kept plan, once the user confirmed it.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `plan_id` | string | yes | The id a plan.* method returned. |
| `confirm` | boolean | yes | Must be true: the user confirmed this plan. |

**Result**

A `apply_result` (see [Shared types](#shared-types)).

**Errors:** operation failed (`-32001`) with `needs_confirmation`, `unknown_plan`, `stale_target` or `apply_failed`; `snapshot_error` when a restore fails, after putting back the previous state; cancelled (`-32800`).

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "plan.apply", "params": {"plan_id": "9f3b2c1d0e4a5b6c", "confirm": true}}
```

### `track.waveform`

The track's waveform, decoded on the file's own timeline and cached in the home. Offered only when tunedex[waveforms] is installed; it runs on the worker, like plans.

**Parameters**

| Name | Type | Required | Meaning |
|---|---|---|---|
| `track` | string | yes | The track's id or the path of its file. |
| `kind` | `"overview"` \| `"detail"` | yes | overview: 1024 bins over the whole track; detail: 150 bins per second. |

**Result**

The cached waveform, or a null path when the file is missing or its audio cannot be decoded.

| Name | Type | Required | Meaning |
|---|---|---|---|
| `path` | string or null | yes | The waveform file in the home's waveform cache: bins of five unsigned bytes (min, max, low, mid, high). It never changes while it exists. |
| `bins` | integer | yes | How many bins the file holds; 0 without one. |
| `bins_per_second` | integer or null | yes | 150 for detail; null for overview and without a file. |
| `duration_us` | integer or null | yes | The decoded audio's length in microseconds, the bins' time span. |

**Errors:** operation failed (`-32001`) with `not_found` for an unknown track; method not found (`-32601`) without tunedex[waveforms].

**Example**

```json
{"jsonrpc": "2.0", "id": 1, "method": "track.waveform", "params": {"track": "5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21", "kind": "overview"}}
```

## Notifications

### `$/progress`

Progress of a running request.

Sent by the server while a request runs: files seen in a folder walk, tracks enriched, or files written.

| Name | Type | Required | Meaning |
|---|---|---|---|
| `id` | string or integer | yes | The id of the running request. |
| `stage` | `"files"` \| `"tracks"` \| `"files_written"` | yes | What is counted. |
| `done` | integer | yes | How many so far. |
| `total` | integer | no | How many in all, when known. |
| `folder` | string | no | The folder being walked, for files. |

**Example**

```json
{"jsonrpc": "2.0", "method": "$/progress", "params": {"id": 7, "stage": "files", "done": 250, "folder": "/home/me/Music"}}
```

### `$/cancel`

Sent by the client to cancel a running plan or apply request.

| Name | Type | Required | Meaning |
|---|---|---|---|
| `id` | string or integer | yes | The id of the request to cancel. |

**Example**

```json
{"jsonrpc": "2.0", "method": "$/cancel", "params": {"id": 7}}
```

## Shared types

### `key`

As in the [`tunedex-tracks`](json.md#tunedex-tracks) document.

### `cue`

As in the [`tunedex-tracks`](json.md#tunedex-tracks) document.

### `beatgrid`

As in the [`tunedex-tracks`](json.md#tunedex-tracks) document.

### `enrich_state`

What enrich found the last time its outcome for the track changed.

| Name | Type | Required | Meaning |
|---|---|---|---|
| `outcome` | `"recognized"` \| `"not_recognized"` \| `"not_in_musicbrainz"` \| `"ambiguous"` \| `"rejected"` \| `"id_conflict"` \| `"failed"` | yes | Why enrich did or did not identify the track. |
| `tried_at` | string | yes | When enrich found this state (ISO 8601, UTC). |
| `fingerprint` | boolean | yes | Whether a fingerprint was taken; false only when failed. |
| `acoustid_id` | string or null | yes | The best AcoustID match, at or above the minimum score. |
| `acoustid_score` | number or null | yes | Its score, from 0 to 1. |
| `recording_id` | string or null | yes | The MusicBrainz recording, when recognized. |
| `release_id` | string or null | yes | The MusicBrainz release, when recognized and known. |

### `track`

As in the [`tunedex-tracks`](json.md#tunedex-tracks) document.

### `listed_track`

As in the [`tunedex-tracks`](json.md#tunedex-tracks) document.

### `tree_node`

A folder, playlist, crate or smartlist; tracks is null for folders.

| Name | Type | Required | Meaning |
|---|---|---|---|
| `id` | string | yes | The node's id; it stays the same while the node exists, through renames and moves. |
| `name` | string | yes | The node's name. |
| `kind` | `"folder"` \| `"playlist"` \| `"crate"` \| `"smartlist"` | yes |  |
| `depth` | integer | yes | 0 at the top of the tree. |
| `tracks` | integer or null | yes | Tracks of a playlist, crate or smartlist. |
| `path` | string | yes | The path to give as a playlist filter, such as Sets/Friday. |
| `entries` | integer or null | yes | A playlist's entries, a repeated track counted each time; null for folders, crates and smartlists. |

### `apply_result`

What applying a plan did.

| Name | Type | Required | Meaning |
|---|---|---|---|
| `status` | `"applied"` \| `"declined"` \| `"nothing"` | yes | applied, or nothing for an empty plan. |
| `snapshot` | string or null | yes | The snapshot taken before writing. |
| `files_written` | integer | yes | Audio files whose tags were written. |
| `operations_applied` | integer | yes | Changes made to the library. |
| `files_trashed` | integer | yes | Files moved to the system trash. |
| `files_renamed` | integer | yes | Files renamed. |
| `warnings` | array of string | yes | Problems that did not stop the apply. |

### `field_change`

| Name | Type | Required | Meaning |
|---|---|---|---|
| `field` | string | yes |  |
| `before` | any value | yes |  |
| `after` | any value | yes |  |
| `by` | string or null | yes |  |

### `plan`

As in the [`tunedex-plan`](json.md#tunedex-plan) document.

### `planned`

A kept plan: apply it with plan.apply and its plan_id.

| Name | Type | Required | Meaning |
|---|---|---|---|
| `plan_id` | string | yes | The id to give plan.apply. |
| `plan` | `plan` | yes | The plan, to show to the user. |

### `error_data`

The data of an operation-failed error: the command line's JSON error.

| Name | Type | Required | Meaning |
|---|---|---|---|
| `code` | string | yes | The stable error code, as in the command line's JSON errors. |
| `message` | string | yes | For people; may change. |
