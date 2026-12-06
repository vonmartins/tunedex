"""Moving a read library onto the file's timeline, and a track onto an app's for writing."""

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tunedex.model.ids import TrackId
from tunedex.model.library import Library
from tunedex.model.track import FILE_TIMELINE, Track
from tunedex.model.unmapped import JSONValue
from tunedex.timing.cases import FileTiming, timing_case
from tunedex.timing.convert import move_times
from tunedex.timing.table import (
    REKORDBOX,
    TABLE_VERSION,
    Correction,
    Offsets,
    correction,
    mixxx_offsets,
)

CaseReader = Callable[[str], tuple[FileTiming | None, bool]]
"""A file's timing case and whether it exists, from its path on this computer."""


def read_case(path: str) -> tuple[FileTiming | None, bool]:
    timing = timing_case(path)
    return timing, timing is not None or Path(path).exists()


def has_times(track: Track) -> bool:
    return bool(track.cues) or track.beatgrid is not None


@dataclass(frozen=True, slots=True)
class Corrected:
    """A read library on the file's timeline, with each track's correction."""

    library: Library
    corrections: dict[TrackId, Correction]


def onto_file_timeline(
    library: Library, offsets: Offsets, cases: CaseReader = read_case
) -> Corrected:
    """``library``, read from the app of ``offsets``, with every time on the file's timeline.

    Only tracks with cues or a grid are corrected, and only they read their file.
    """
    tracks: list[Track] = []
    corrections: dict[TrackId, Correction] = {}
    for track in library.tracks.values():
        if not has_times(track):
            tracks.append(track)
            continue
        timing, exists = cases(track.path_origin)
        found = correction(offsets, timing, exists=exists)
        corrections[track.id] = found
        tracks.append(_moved(track, -found.offset_us))
    return Corrected(Library.build(tracks, library.playlists), corrections)


def onto_app_timeline(
    track: Track, offsets: Offsets, cases: CaseReader = read_case
) -> tuple[Track, Correction | None]:
    """``track`` with its times on the timeline of the app of ``offsets``, to write there.

    Times on that app's timeline already are kept. Times on another app's timeline go
    through the file's, and are kept unchanged when either step has no offset.
    ``None`` for a track without times.
    """
    if not has_times(track):
        return track, None
    timing, exists = cases(track.path_origin)
    target = correction(offsets, timing, exists=exists)
    if track.timeline == offsets.app:
        return track, dataclasses.replace(target, offset_us=0, reason=None, detail=None)
    if track.timeline == FILE_TIMELINE:
        return _moved(track, target.offset_us), target
    source = correction(timeline_offsets(track.timeline), timing, exists=exists)
    if not source.corrected:
        return track, source
    if not target.corrected:
        return track, target
    return _moved(track, target.offset_us - source.offset_us), target


def legacy_onto_file_timeline(library: Library, cases: CaseReader = read_case) -> Library:
    """``library`` with the times of tracks still on an app's timeline moved onto the file's.

    For comparing the library with what a target holds, which is read on the files'
    timeline. Times without an offset for the file are kept, as a read keeps them.
    """
    if all(t.timeline == FILE_TIMELINE for t in library.tracks.values()):
        return library
    tracks = [rebased(t, legacy_offset(t, cases)) for t in library.tracks.values()]
    return Library.build(tracks, library.playlists)


def legacy_offset(track: Track, cases: CaseReader = read_case) -> int:
    """The offset in µs of the app whose timeline ``track``'s times are on, for its file."""
    if track.timeline == FILE_TIMELINE or not has_times(track):
        return 0
    timing, exists = cases(track.path_origin)
    return correction(timeline_offsets(track.timeline), timing, exists=exists).offset_us


def rebased(track: Track, offset_us: int) -> Track:
    """``track``, on an app's timeline at ``offset_us`` from its file's, on the file's."""
    if track.timeline == FILE_TIMELINE:
        return track
    return dataclasses.replace(_moved(track, -offset_us), timeline=FILE_TIMELINE)


def recorded(found: Correction) -> dict[str, JSONValue]:
    """A correction as the library records it per source (``source_values.timing``)."""
    timing = found.timing
    return {
        "case": None if timing is None else timing.case.value,
        "samples": found.samples or 0,
        "sample_rate": None if timing is None else timing.sample_rate,
        "table": TABLE_VERSION,
        "reason": None if found.reason is None else found.reason.value,
    }


def found_elsewhere(
    track: Track, before: Correction, offsets: Offsets, cases: CaseReader = read_case
) -> tuple[Track, Correction]:
    """A read ``track``, corrected by ``before`` at its source path, now at a local path.

    Its times are corrected again for the file at the new path.
    """
    timing, exists = cases(track.path_origin)
    found = correction(offsets, timing, exists=exists)
    return _moved(track, before.offset_us - found.offset_us), found


def timeline_offsets(app: str) -> Offsets:
    """The offsets of the app whose timeline a library from before timing correction holds."""
    if app == "mixxx":
        return mixxx_offsets()
    return Offsets("rekordbox", REKORDBOX)


def _moved(track: Track, delta_us: int) -> Track:
    if delta_us == 0:
        return track
    moved = move_times(track.cues, track.beatgrid, delta_us)
    return dataclasses.replace(track, cues=moved.cues, beatgrid=moved.beatgrid)
