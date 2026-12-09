# Timing offsets

The same MP3 can have its beat grid 25 ms later in Mixxx than in another app, and 50 ms later in Rekordbox. tunedex keeps cue, loop and grid times so that they stay on the beat in every app it imports from and exports to.

```sh
tunedex import rekordbox ~/rekordbox.xml   # the plan says how many tracks were corrected
tunedex shift -26 --playlist Techno/Peak   # move times by hand, for what is not corrected
```

## Why apps disagree

An MP3 does not start with the music. The encoder adds a delay of silence before it, and the decoder adds its own. A LAME encoder writes how long that delay is in an Info frame at the start of the file, so a decoder can skip it; other encoders write no such frame, or one without the delay.

Each app decodes the start differently: one skips the declared delay, another keeps part of it. A cue placed on a kick is a time from the start of the decoded audio, so the same kick has a different time in each app. Lossless files (WAV, AIFF, FLAC, ALAC) have no delay, and all apps agree on them.

## The file's timeline

tunedex stores every time on the file's own timeline: where the music is in the audio as it was before encoding, which is what a decoder that skips the declared delay gives. No app is the reference.

- **Importing** moves each track's times from the app's timeline onto the file's.
- **Exporting** moves them onto the target app's timeline.

The offset depends on the app and on how the file starts, which tunedex reads from the first bytes of the audio. Only tracks with cues, loops or a grid are read, and nothing is written to them.

## Which files are corrected

The offsets were measured with test files in Mixxx 2.5 on Linux and Rekordbox 7.3, and checked on real libraries. They are counted in samples at the file's sample rate:

| | Lossless | MP3 without an Info frame | MP3 with a LAME Info frame |
|---|---|---|---|
| Mixxx, Linux and Windows | 0 | 0 | 1105 (25 ms at 44.1 kHz) |
| Rekordbox 5 to 7 | 0 | 1058 (24 ms) | 2210 (50 ms) |

Mixxx on Windows is assumed to decode as on Linux.

The other cases are taken as the app gives them, in both directions, and the plan counts them:

- MP3 with an Info frame written by another encoder, such as ffmpeg (Lavf, Lavc). The test files gave an offset that real files of this kind do not show, so none is used;
- MP3 with a VBRI header, or with a damaged Info frame;
- AAC and other formats;
- files that are not on this computer, or whose start cannot be read;
- Mixxx on macOS, which decodes with the system's decoder;
- Rekordbox versions before 5 or after 7.

## The timing line of a plan

Imports and exports that carry cue or grid times say what happened to them:

```text
Timing: 9 tracks corrected, 1 not corrected
  1 not corrected: no offset is measured for MP3 with an Info frame by another encoder
```

A plan that reads or writes no times has no timing line. In `--json` output it is the plan's [`timing`](../reference/json.md#timing) object.

## Libraries from before timing correction

Older versions of tunedex stored times as Mixxx gave them. Those tracks are marked as being on Mixxx's timeline (`"timeline": "mixxx"` in `tunedex show --json`), and nothing moves on upgrade:

- exporting to Mixxx writes their times unchanged;
- the next import from Mixxx moves them onto the file's timeline, keeping any change you made in tunedex meanwhile.

## Shifting times by hand

When a grid is off in every app, for a file tunedex does not correct or for any other reason, move it by hand:

```sh
tunedex shift -26 --where "artist=Rødhåd"            # show the plan
tunedex shift -26 --where "artist=Rødhåd" --apply
```

- The amount is in milliseconds, up to three decimals: positive moves times later, negative earlier, at most 1000 ms either way.
- Tracks are chosen with the filters of `tunedex list`: `--track`, `--where`, `--any`, `--search`, `--under`, `--playlist`, `--source` and `--missing`. Without filters, every track with cues or a grid is shifted.
- A cue that would start before 0 starts at 0, a loop that would end at 0 or before is dropped, and a grid marker that would fall before 0 moves forward by whole beats, keeping its place in the bar. The plan counts them.

Only the library changes, after a [snapshot](snapshots.md). The next export carries the new times to your apps.
