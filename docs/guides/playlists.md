# Editing playlists

The playlist tree holds four kinds of nodes. Each kind has its own command:

| Command | Edits |
|---|---|
| `tunedex playlist` | **Playlists**: tracks in an order you choose. A track may appear more than once. |
| `tunedex crate` | **Crates**: a set of tracks, with no order and no repeats. |
| `tunedex smartlist` | **Smartlists**: the tracks that some rules select, always up to date. |
| `tunedex folder` | **Folders**, which hold the other three and other folders. |

`tunedex playlists` shows the whole tree.

```sh
tunedex folder create Sets --apply
tunedex playlist create Friday --in Sets --apply
tunedex playlist add Sets/Friday --where "genre=Techno" --sort bpm --apply
tunedex playlist reorder Sets/Friday 5 --to 1 --apply      # entry 5 becomes the first
tunedex crate create Techno --apply
tunedex crate add Techno --where "genre=Techno" --apply
tunedex smartlist create "Fast DnB" --rule "genre=Drum And Bass" --rule "bpm>=172" --apply
tunedex playlist show Sets/Friday
```

Like every change in tunedex, each command shows its plan first and changes nothing without `--apply`. With `--apply` it asks for confirmation, unless you also give `--yes`. Every applied edit can be undone from its [snapshot](snapshots.md).

Each command does one thing: create one node, add one set of tracks, and so on. Programs that need several edits in one plan, such as a drag of many tracks, use `plan.playlists` in [`tunedex rpc`](from-another-program.md).

The folders here are folders of the playlist tree. The folders on disk that hold your music are managed with [`tunedex library`](scan.md#library-folders).

## Naming a node

A node is named by its path of names joined with `/`, as `tunedex playlists` shows it, such as `Sets/Friday`. It can also be named by its id, which `show` prints. Use the id when a name holds a `/`, as in `AC/DC`.

A node that does not exist is an error, which suggests close paths. Each command works only on its own kind of node. For example, `tunedex crate rename Sets/Friday Saturday` on a playlist fails and says to use `tunedex playlist rename`.

## Creating, renaming, moving and deleting

Every kind has these commands:

- `create NAME`. It goes at the top of the tree, or into the folder given with `--in FOLDER`, after the nodes already there. `--position N` puts it in place N among them instead.
- `rename NODE NAME`.
- `move NODE`:
  - with `--in FOLDER`, into another folder;
  - with `--top`, to the top of the tree;
  - with neither, it stays in its folder, so that `--position N` changes only its place there.
- `delete NODE`. Deleting a folder deletes everything in it. The tracks stay in the library.
- `show NODE`. It prints the node's path, kind, id and number of tracks. A smartlist also shows its match mode and rules. With `--json` it prints the [`tunedex-playlist`](../reference/json.md#tunedex-playlist) document.

## Choosing tracks

`playlist add`, `crate add` and `crate remove` choose their tracks with the options of `tunedex list`: `--track`, `--where`, `--any`, `--search`, `--under`, `--playlist`, `--source` and `--missing`. Run `tunedex list` with the same options first to see the tracks. At least one option is needed, so a command never takes the whole library by mistake.

- **`playlist add`** adds the tracks in the order `tunedex list` prints them. That order is artist, title and path, unless you pass `--sort FIELD` and `--descending`. They go at the end, or at entry `--position N`. With `--unique`, tracks the playlist already holds are skipped.
- **`crate add`** adds the chosen tracks the crate does not hold. **`crate remove`** removes the chosen tracks it holds.

## Playlist entries

The entries of a playlist are counted from **1**, as in DJ apps. Run `tunedex list -p Sets/Friday --sort position` to see them in order.

- `tunedex playlist remove Sets/Friday 2 5` removes entries 2 and 5.
- `tunedex playlist remove Sets/Friday --track ~/Music/a.mp3` removes every entry of that track instead.
- `tunedex playlist reorder Sets/Friday 7 8 --to 1` takes entries 7 and 8, in that order, and puts them first.

JSON documents count positions from **0**, as [`tunedex rpc`](from-another-program.md) does. The `position` that `tunedex list --json` prints for entry 1 is 0.

## Smartlist rules

A smartlist's rules are written as [`--where` expressions](../reference/rules.md#-where). Give each one with `--rule`:

```sh
tunedex smartlist create "Peak time" --rule "genre=Techno" --rule "bpm>=135" --rule "energy>=8"
tunedex smartlist rules "Peak time" --rule "bpm>=138"        # replace the rules
tunedex smartlist rules "Peak time" --match any               # one rule is enough
```

With `--match all`, the default, every rule must hold. With `--match any`, one is enough. `smartlist rules` replaces all the rules given with `--rule`, and keeps them when only `--match` changes.
