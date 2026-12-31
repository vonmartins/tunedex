# Using tunedex from another program

A TUI, a desktop app, a web front end or a script can build on tunedex in three ways:

- **From any language**, run the `tunedex` commands with `--json` and read their output. Best for scripts.
- **From an app in any language**, start one `tunedex rpc` process and talk to it over its standard input and output. Best for apps that stay open: the library is opened once, you get progress and can cancel, and you can browse while a long operation runs.
- **From Python**, import `tunedex` and call its [API](../reference/python-api.md).

All three give the same guarantees as the command line: nothing is written without a plan, a snapshot and a confirmation.

## With `--json`

Every command except `rpc` accepts `--json`. Standard output then holds exactly one JSON document, whose `format` and `version` name its shape. The [JSON formats](../reference/json.md) reference describes each one.

```console
$ tunedex list --where "bpm>=170" --json
{
  "format": "tunedex-tracks",
  "version": 1,
  "tracks": [ ... ]
}
```

- Check `format` and `version` before reading a document. A new version means an incompatible change; new fields can appear at any time.
- Questions and progress go to standard error, never to standard output.
- The [exit code](../reference/errors.md#exit-codes) is 0 on success, 1 on an expected error and 2 on wrong usage.
- An expected error is a JSON document on standard error, with a stable [`code`](../reference/errors.md#error-codes):

```json
{"error": {"code": "unknown_playlist", "message": "no playlist or folder at 'Nope'"}}
```

### Showing a plan and applying it

A client applies a plan its user confirmed in two steps:

1. Run the command without `--apply`. You get the plan as a [`tunedex-plan`](../reference/json.md#tunedex-plan) document, and nothing is written. Show it to the user.
2. If the user accepts, run the same command with `--apply --yes`. The document now also has a `result`.

```sh
tunedex fix --json                  # 1. the plan, to show
tunedex fix --apply --yes --json    # 2. after the user accepts
```

The second run makes the plan again from the current state and applies that one, so its document shows what was actually applied. If the library or the target changes while it runs, it fails with `stale_target` and writes nothing.

Without `--yes`, a command that would ask for confirmation fails with `needs_yes` when standard input is not a terminal. A client therefore never hangs on a question.

### Merging duplicates without questions

`tunedex dupes --merge` asks about each group in a terminal. A client gives every answer as an option instead:

```sh
tunedex dupes --json                                     # the groups, to show
tunedex dupes --merge --keep ~/Music/a.flac --skip ~/Music/c.mp3 --ignore ~/Music/e.mp3 --json
tunedex dupes --merge --keep ~/Music/a.flac --skip ~/Music/c.mp3 --ignore ~/Music/e.mp3 --apply --yes --json
```

`--keep PATH` keeps that track in its group, `--skip PATH` leaves its group unmerged, and `--ignore PATH` marks its group as not duplicates. Groups without an answer take the suggested track.

### Using the right library

Pass `--home PATH` before the command, or set `TUNEDEX_HOME`, to choose the [home](../reference/environment.md). Without either, tunedex uses the user's default home, the same one the user's own `tunedex` commands use.

## With `tunedex rpc`

`tunedex rpc` serves the library of a home to one app, as [JSON-RPC 2.0](https://www.jsonrpc.org/specification) messages: one JSON object per line, UTF-8, on the process's standard input and output. The app starts the process, keeps it running, and closes its standard input to stop it. Standard output carries only protocol messages; anything the app should log comes on standard error. The [Protocol](../reference/rpc.md) reference lists every method.

### Starting and the handshake

Start `tunedex rpc`, with `--home` before `rpc` to choose the [home](../reference/environment.md). The first request must be `rpc.hello`, naming the protocol major version the app speaks:

```json
{"jsonrpc": "2.0", "id": 1, "method": "rpc.hello", "params": {"protocol": "1"}}
```

```json
{"jsonrpc": "2.0", "id": 1, "result": {"protocol": "1.3.0", "tunedex": "0.2.0", "home": "/home/me/.local/share/tunedex", "library_exists": true, "methods": ["rpc.hello", "rpc.schema", "library.status"], "notifications": ["$/progress", "$/cancel"]}}
```

A server that speaks another major version answers with an error. Within a major version, methods and result fields are only added: ignore the fields you do not know.

### Browsing

`library.tracks` takes the same filters as `tunedex list`, plus a sort and a page:

```json
{"jsonrpc": "2.0", "id": 2, "method": "library.tracks", "params": {"where": ["bpm>=125"], "sort": {"field": "bpm", "descending": true}, "offset": 0, "limit": 200}}
```

The result has the page's tracks and `total`, the number of tracks the filters select. A page holds 500 tracks by default and at most 5000. `library.playlists` gives the playlist tree, with each node's `id`, and `library.playlist` one node, with a smartlist's rules. `library.track` gives one track with its playlists. `library.dupes` gives the duplicate groups as `tunedex dupes --json` does, and `library.locations` says where imports and exports read and write when a plan names no location, so a wizard can show it before the user starts.

To know when to read again, poll `library.revision`: the number grows with every change to the library, also changes made by the command line.

### Covers

`track.artwork` gives the path of the track's cover, extracted once from the audio file into the home's `cache/artwork` folder, with its media type and size. Load the image from that path. A track without a picture gives `null` values, not an error. Identical covers, such as an album's, share one file. From the command line, `tunedex show TRACK --artwork FILE` saves the cover to a new file.

### Waveforms

`track.waveform` gives the path of a track's waveform, made once from its audio into the home's `cache/waveforms` folder:

```json
{"jsonrpc": "2.0", "id": 6, "method": "track.waveform", "params": {"track": "5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21", "kind": "overview"}}
```

The file holds `bins` bins of five unsigned bytes: `min` and `max`, the lowest and highest sample in the bin mapped from -1…1 to 0…255, then `low`, `mid` and `high`, the energy below 250 Hz, up to 4 kHz and above, each scaled against the band's loud level in the track (a few louder bins reach 255). An `overview` has 1024 bins over the whole track; a `detail` has `bins_per_second` (150) bins per second. Both cover `duration_us`, the decoded audio, on the same timeline as cue and grid times, so bin `n` of a detail starts at `n / 150` seconds. A missing file, or audio that cannot be decoded, gives a `null` path and 0 bins, not an error.

The first request for a track decodes it, about a second for a 6-minute track, so it runs on the worker like plans; both kinds are made at once, and later requests read the cache until the file changes. Waveforms need the optional dependencies (see [Install](../install.md#optional-waveforms-for-apps)): without them, `track.waveform` is not in `rpc.hello`'s `methods`. To make them ahead of time, so the app draws them at once, run `tunedex waveforms` (every track, or those its selection options choose): it fills the same cache and changes nothing else.

### Planning, confirming and applying

Each operation of the command line has a `plan.*` method that writes nothing and keeps the plan: `plan.scan`, `plan.import`, `plan.fix`, `plan.merge`, `plan.relocate`, `plan.enrich`, `plan.export`, `plan.write_tags`, `plan.rename`, `plan.organize`, `plan.folders`, `plan.playlists`, `plan.shift` and `plan.edit`. Its result is a `plan_id` and the plan as a [`tunedex-plan`](../reference/json.md#tunedex-plan) document, to show to the user:

```json
{"jsonrpc": "2.0", "id": 3, "method": "plan.scan", "params": {"folder": "/home/me/Music"}}
```

When the user accepts, apply the plan by its id. `confirm` must be `true`:

```json
{"jsonrpc": "2.0", "id": 4, "method": "plan.apply", "params": {"plan_id": "9f3b2c1d0e4a5b6c", "confirm": true}}
```

`plan.fix`, `plan.enrich`, `plan.write_tags`, `plan.rename`, `plan.organize`, `plan.shift` and `plan.edit` take the filters of `library.tracks`, all of which must hold: `tracks` (ids or file paths), `where`, `any`, `search`, `under`, `playlists`, `sources` and `missing`. Send the ids of the rows the user selected, or the open view's filters to act on all of it. With no filter, a plan covers every track, except `plan.edit`, which needs one. `plan.edit` sets the same values on every selected track, and adds and removes tags; `null` clears a field:

```json
{"jsonrpc": "2.0", "id": 5, "method": "plan.edit", "params": {"tracks": ["5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"], "set": {"genre": "Techno", "comment": null}, "add_tags": ["peak"]}}
```

It changes the library only: writing the new values into the files is `plan.write_tags`.

`plan.playlists` edits the playlist tree. It takes a list of `operations`, run in order, each on the tree the earlier ones leave, and makes one change with one snapshot, so one drag of several tracks is one undo:

```json
{"jsonrpc": "2.0", "id": 6, "method": "plan.playlists", "params": {"operations": [{"op": "create", "kind": "playlist", "name": "Sunday", "parent": "Sets"}, {"op": "add", "playlist": "Sets/Sunday", "tracks": ["5f0c7a52-5d1e-4c11-9a5e-0b7b0e8f3d21"], "unique": true}]}}
```

- **Nodes** are named by `id` or by path. Send ids: they stay the same through renames and moves, and they reach names that hold a `/`. A path is resolved on the tree the earlier operations left, so after a rename use the new name.
- **Operations:** `create` (a folder, playlist or smartlist under `parent`, at `position`), `add` (tracks into a playlist at `position`; with `unique`, tracks it holds are skipped), `remove` (entry positions), `reorder` (entry positions moved together so the first lands at `to`), `rename`, `move` (to another folder, or the top with `parent` null), `delete` (a folder with everything in it) and `rules` (a smartlist's `match` and rules, each a `--where` expression such as `bpm>=128` or `{field, op, values}`).
- **Positions:** `library.tracks` with one playlist in `playlists` and the sort `position` gives a row per entry, a repeated track once per entry, each with its `position`. Send those positions to `remove` and `reorder`. A playlist node's `entries` above its `tracks` means it repeats tracks.
- **Crates:** a node of kind `crate` holds each track once and has no order. `add` skips the tracks it already holds and takes no `position`; `remove` takes its `tracks` by id instead of `positions`; `reorder` and the sort `position` do not apply to it.
- **Field values:** `library.values` gives the distinct values of one field among the tracks a filter selects, each with how many tracks hold it, for a rule editor or filter chips that offer what the library holds. A listed value written as `field=value` in `where` selects exactly that many tracks.
- **Library folders:** `library.folders` lists the user's music folders and `plan.folders` adds and removes them. `plan.scan` without `folder` scans them all; with a folder inside one of them it scans only that part, so an app that watches the folders can plan a scan of just the folder that changed.
- **Errors** name the operation by its index, and nothing is planned. A renamed or moved copy of a Mixxx playlist still goes back to its Mixxx list on export.

The result says what was done and names the snapshot taken before writing. A plan is forgotten once applied. The server keeps the last 16 plans it made; plans are lost when it stops. If the library or the target changed since the plan was made, applying fails with `stale_target` and writes nothing: make the plan again.

### Undo

Every apply names the snapshot it took first, and the plan names its `target`. To undo the apply, plan a restore of that snapshot, show it, and apply it like any plan:

```json
{"jsonrpc": "2.0", "id": 6, "method": "plan.restore", "params": {"target": "library", "snapshot": "000003-20261207T101500Z"}}
```

Its result is a `plan_id` and a [`tunedex-restore`](../reference/json.md#tunedex-restore) document without `result`: the files it puts back or removes and the renames it undoes. Applying it takes a `pre-restore` snapshot first and names it in the apply result, so a restore can be undone the same way. `library.snapshots` lists every snapshot, newest first. While a restore puts back the library itself, reads wait for it to end.

### Progress and cancelling

While a plan or an apply runs, the server sends `$/progress` notifications, at most ten a second, with the request's `id`:

```json
{"jsonrpc": "2.0", "method": "$/progress", "params": {"id": 3, "stage": "files", "done": 250, "folder": "/home/me/Music"}}
```

To cancel it, send `$/cancel` with the request's id. The request is answered with the cancelled error (`-32800`), and the library and the files stay as they were: tag writes already done are restored from the snapshot. Cancelling takes effect at the operation's next progress report.

```json
{"jsonrpc": "2.0", "method": "$/cancel", "params": {"id": 3}}
```

Plans and applies run one at a time, in the order they were sent. Reads keep answering meanwhile, and see the library as it was before the running apply.

### Errors

An expected failure is a JSON-RPC error with code `-32001`, whose `data` is the command line's [JSON error](../reference/errors.md#error-codes): read `data.code`. The other codes are listed in [Errors](../reference/errors.md#tunedex-rpc-errors).

```json
{"jsonrpc": "2.0", "id": 3, "error": {"code": -32001, "message": "/home/me/Musc does not exist", "data": {"code": "not_found", "message": "/home/me/Musc does not exist"}}}
```

### Types from the schemas

Every method's params and result, and every notification, has a JSON Schema. `rpc.schema` returns them, with the shared `defs.json` they reference. Generate your app's types from them, for example with `json-schema-to-typescript`, instead of writing them by hand.

### A small client in Node

```js
import { spawn } from "node:child_process";
import readline from "node:readline";

const engine = spawn("tunedex", ["rpc"], { stdio: ["pipe", "pipe", "inherit"] });
const waiting = new Map();
let nextId = 1;

readline.createInterface({ input: engine.stdout }).on("line", (line) => {
  const message = JSON.parse(line);
  if (message.id === undefined) {
    console.log("progress", message.params);  // $/progress
  } else {
    const { resolve, reject } = waiting.get(message.id);
    waiting.delete(message.id);
    message.error ? reject(message.error) : resolve(message.result);
  }
});

function call(method, params = {}) {
  const id = nextId++;
  engine.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
  return new Promise((resolve, reject) => waiting.set(id, { resolve, reject }));
}

await call("rpc.hello", { protocol: "1" });
const page = await call("library.tracks", { sort: { field: "bpm" }, limit: 50 });
console.log(page.total, page.tracks.map((t) => t.title));
const { plan_id, plan } = await call("plan.scan", { folder: "/home/me/Music" });
if (!plan.empty /* and the user accepted */) {
  console.log(await call("plan.apply", { plan_id, confirm: true }));
}
engine.stdin.end();
```

## From Python

Import `tunedex`. The names it exports are the stable API; every other module is internal.

```python
import tunedex

home = tunedex.Home(tunedex.resolve_home())  # the home of the command line, or pass a path

with home.engine() as engine:
    # Browse
    for track in tunedex.select(engine.store, where=[tunedex.parse_where("bpm>=170")]):
        print(track.artist, track.title, track.bpm)

    # Plan, show, apply
    plan = engine.plan_scan("/path/to/music")
    print(tunedex.render_text(plan))
    result = home.apply(engine, plan, confirm=tunedex.assume_yes)
    print(result.status, result.snapshot)
```

- `resolve_home()` picks the home the way the command line does: the given path, then `TUNEDEX_HOME`, then the default.
- Planning never writes. In a home without a library, the engine plans on an empty library in memory, and `home.apply` creates the library when it applies. For browsing only, `tunedex.open_library()` is a shortcut for `Home(resolve_home()).engine()`.
- `confirm` is called with the plan and returns whether to go ahead, so an app can ask its user there. `assume_yes` accepts every plan.
- `to_json(plan, result)` gives the same document as `--json`.
- A plan can be applied later, after the user has looked at it. If the library or the target changed since the plan was made, applying raises `StaleTargetError` and writes nothing: make the plan again.
- Errors are the exception classes listed in the [API reference](../reference/python-api.md#errors).
- Importing `tunedex` does not load the command-line layer, so it is cheap to embed.
