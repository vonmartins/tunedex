# Organizing files

`organize` moves every track's file into one folder, at a path built from its tags: `~/Downloads/new/x.mp3` becomes `~/Music/Techno/Rødhåd - Target.mp3`.

```sh
tunedex folders main ~/Music                     # where organize moves files to
tunedex organize                                 # show where each file would go
tunedex organize --apply
tunedex organize --pattern "{genre|Unsorted}/{artist}/{artist} - {title}"
tunedex organize --under ~/Downloads --apply     # only the files of one folder
tunedex organize --clean                         # also trash .asd, images, .txt...
```

The plan shows each old and new path. Nothing moves until `--apply`.

## Where files go

Files go into the **main library folder**. The first [library folder](scan.md#library-folders) you add is the main one; choose another with `tunedex folders main PATH`. `tunedex folders` marks it `(main)`.

`--to FOLDER` moves the files somewhere else for one run, without changing the main folder. A folder that is not a library folder gets a warning: the next `scan` with no folder does not look there.

With no library folder and no `--to`, `organize` stops and says so.

Every track of the library moves, wherever its file is: in a library folder, in `~/Downloads`, or on another drive. Use the selection options (`--under`, `--where`, `--playlist`, `--track`...) to move only some.

## Patterns

The default pattern is `{genre|Unsorted}/{artist} - {title}`. The pattern for a run comes from:

1. `--pattern`;
2. otherwise, the `organize` section of the [rules file](../reference/rules.md#organize);
3. otherwise, the default.

A pattern for `organize` is a [rename pattern](rename.md#patterns) with folders: `/` separates them. Each folder and the file name are made [safe](rename.md#safe-names) on their own, so a `/` inside a tag, as in `AC/DC`, becomes `_` and never makes a folder.

`{field|text}` gives a **fallback**: `text` is used when the track has no value for the field. `{genre|Unsorted}` puts tracks with no genre in `Unsorted`. A track that lacks a field with no fallback goes to the [Unsorted folder](#the-unsorted-folder).

## The Unsorted folder

A track the pattern cannot name goes to the `Unsorted` folder of the destination, under the file name it has now. It is a track that lacks a field with no fallback, such as a download with no artist tag, or one the pattern gives an empty folder or file name, such as an artist of only dots. One warning counts these tracks by what they lack, such as `12 tracks with no artist go to Unsorted`. There they are easy to find, tag, and organize again.

The folder's name comes from:

1. `--unsorted NAME`;
2. otherwise, `unsorted` in the `organize` section of the [rules file](../reference/rules.md#organize);
3. otherwise, `Unsorted`.

It is one folder name, such as `Inbox`, and not a path. `--unsorted ""` skips these tracks instead, with a warning for each.

## Skips

Nothing is ever overwritten. These files stay where they are, and a warning names them:

- with no Unsorted folder, a track the pattern cannot name;
- a missing file;
- a path another file already has, ignoring case;
- two tracks that would get the same path: both stay.

Running `organize` again on an organized library plans nothing.

## Folders

Folders the new paths need are created. Folders the moves leave empty are removed, with their parents while they are empty too, but only inside a library folder: never a library folder itself, and never a folder outside them, such as `~/Downloads`.

## Moving to another drive

On one drive, a move is a rename: instant, whatever the size. Between drives, the file is copied next to its new path, flushed to disk, compared with the original by size and SHA-256, given its name, and only then is the original removed. If any step fails, the original stays and the copy goes. The plan says how many files and how many bytes move between drives.

## Cleaning other files

With `--clean`, the files of the library folders that are neither audio nor playlists go to the system trash: Ableton `.asd` files, cover images, `.txt` and `.nfo` files, `desktop.ini`, `.DS_Store`... The plan lists each one with its size.

These stay:

- audio files, including formats tunedex does not scan, such as `.opus` or `.wma`;
- playlists (`.m3u`, `.m3u8`, `.pls`, `.xspf`) and `.cue` sheets;
- hidden folders, such as `.git`, and everything in them;
- symbolic links;
- the tunedex home and its snapshots, if they are inside a library folder;
- anything outside the library folders. With `--under`, only that folder is cleaned.

Cleaning only happens with `--clean`. The files go to the system trash, not to a snapshot: a [restore](snapshots.md) does not bring them back, so take them back from the system trash.

## The library and other apps

The library follows the new paths in the same apply. Tracks keep their id, tags, cues and playlists, and the next scan finds nothing new or missing.

Other apps still list the old paths: a Mixxx database, M3U playlists you exported, or a beets library. The plan warns about each one tunedex knows the tracks are in. Export to them again after organizing. A Mixxx export matches tracks by path, so Mixxx then sees the moved files as new tracks and keeps the old entries.

## Undo

The apply takes a snapshot of the target `renames`, as [rename](rename.md#undo) does.

```sh
tunedex snapshot list renames
tunedex snapshot restore renames 000001-20261212T110000Z --apply
```

The restore moves each file back, creating the folders it had, removes the folders the organize created that are left empty, and puts the library back. Files sent to the trash by `--clean` are not restored.

If a move fails halfway, the files already moved go back, the folders created for them go, and the library is left as it was.
