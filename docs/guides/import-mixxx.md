# Importing from Mixxx

Bring your Mixxx library into tunedex: tracks, keys, cues, loops, beat grids, playlists and crates.

```sh
tunedex import mixxx                              # Mixxx's own library: show the plan
tunedex import mixxx --apply
tunedex import mixxx ~/mixxx-test --apply         # another profile, or a mixxxdb.sqlite file
```

Without a path, tunedex reads the library of Mixxx's default profile. `tunedex status` shows that path and whether a Mixxx library is there.

## What is imported

- **Imported:** tracks with their tags, BPM and key, hot cues, the main cue, loops, beat grids, playlists and crates.
- **Not imported:** the Auto DJ queue and the history. The plan says how many were skipped.
- **Only read:** tunedex reads a consistent copy of Mixxx's database, so the import works even while Mixxx is running. Nothing in Mixxx changes.

## Playlists and crates

The first import copies Mixxx's playlists and crates into a `Mixxx` folder in tunedex, as `Mixxx/Playlists/...` and `Mixxx/Crates/...`. Playlists stay playlists, with their order and repeats; crates stay crates: sets of tracks, each once, with no order of their own. From then on they are tunedex's own: rename, move, edit or delete them as you like, and [export](export-mixxx.md) them back to Mixxx.

- **Later imports never change a copy.** Tracks added to a playlist in Mixxx, or a playlist deleted there, do not change tunedex's copy. Make playlist changes in tunedex.
- **New playlists still arrive.** A playlist or crate created in Mixxx after the last import is copied at the next one, into the copy of `Playlists` or `Crates` if it still exists, or else into the `Mixxx` folder.
- **Deleted copies stay deleted.** A copy you delete in tunedex is not imported again.
- **Exported playlists are not copied back.** A playlist tunedex wrote to Mixxx is linked to it, even after you rename or delete it in tunedex.

Libraries made with an earlier version keep their `Mixxx` folder as it is. Their copies of Mixxx crates, and the playlists you made inside the copy of `Crates`, become crates when the library is upgraded, without repeated tracks. The next import or export links its playlists to the ones in Mixxx, and from then on they behave as copies.

## Importing again

Tracks are matched by path, and then by Mixxx's own track id.

- **The first import** only fills fields that are empty in tunedex.
- **Later imports** take the changes made in Mixxx since the last one. If you also edited the same field in tunedex, tunedex keeps your value and the plan lists a **conflict**.

So you can keep using Mixxx and re-import whenever you like.

## Only part of the library

If some files are not on this computer yet, `--find-in` looks for them under a folder, the way [`relocate`](relocate.md) does, and imports only the tracks it finds:

```sh
tunedex import mixxx --find-in ~/Music/Copied --apply
```

Run it again after copying more files. The tracks imported before are recognized.

## Trying it safely

Start Mixxx with a separate profile, so that your real library is never involved:

```sh
mixxx --settingsPath ~/mixxx-test
tunedex import mixxx ~/mixxx-test
```

To send the library back to Mixxx, see [exporting to Mixxx](export-mixxx.md).
