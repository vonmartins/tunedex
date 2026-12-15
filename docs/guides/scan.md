# Scanning music folders

`scan` brings the library in line with the audio files in a folder: it adds new files, reads the tags of changed ones, follows files that moved, and marks missing the ones that are gone. The files are only read.

```sh
tunedex scan ~/Music            # show the plan
tunedex scan ~/Music --apply
```

## Library folders

Instead of naming a folder at every scan, choose your music folders once. `scan` with no folder then scans all of them, in one plan.

```sh
tunedex folders add ~/Music /media/usb/Music --apply
tunedex folders                 # list them, and whether each is here now
tunedex scan --apply            # scan every library folder
```

- Adding and removing folders is a plan like any other change, with a snapshot you can [restore](snapshots.md).
- A folder inside a library folder is already scanned with it, so it cannot be added. A folder that holds library folders replaces them.
- Removing a folder does not change its tracks. They stay in the library, with their playlists and cues.
- One library folder is the **main** one: [`organize`](organize.md) moves files there. The first folder you add is the main one; `tunedex folders main PATH` chooses another, and `tunedex folders` marks it `(main)`.
- A library folder that is not on this computer now, such as an unplugged drive, is skipped with a warning. Its tracks are left as they are, not marked missing.

Apps that use tunedex share the same folders, through `library.folders` and `plan.folders` in [`tunedex rpc`](../reference/rpc.md).

## Scanning one part

`scan` with a folder looks only at the tracks under it, whether or not it is a library folder. Tracks elsewhere are never marked missing because they were not scanned. This is how to pick up the files that just landed in a download folder:

```sh
tunedex scan ~/Music/incoming --apply
```

## Moved files

A file that disappears from one place and appears in another, with the same size and quick hash, is recognized as moved: the track keeps its id, tags, cues and playlists, and only its path changes.

A scan of the new place is enough, even when the old place is in another folder that is not scanned, as long as the file is no longer at its old path. A copy, whose original is still there, is a new track. When several tracks match the same file, the file is added as new and the plan warns about it.

## Missing files

A track whose file is gone from the scanned folder is marked missing, never removed: it keeps its playlists, and it is marked present again when its file comes back. `tunedex list --missing` lists them, and [`relocate`](relocate.md) finds files that moved while tunedex was not looking.
