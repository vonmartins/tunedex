"""Planning a manual shift of the cue, loop and grid times of chosen tracks."""

import dataclasses
from collections.abc import Iterable
from dataclasses import dataclass

from tunedex.adapters.losses import display_name
from tunedex.model.track import Track
from tunedex.planning.diff import diff_tracks
from tunedex.planning.model import TrackChange
from tunedex.store.operations import EditTrack
from tunedex.timing.apply import has_times
from tunedex.timing.convert import move_times

MAX_SHIFT_US = 1_000_000
"""The largest shift either way: one second."""

_TIME_FIELDS = ("cues", "beatgrid")


@dataclass(frozen=True, slots=True, kw_only=True)
class ShiftPlan:
    operations: tuple[EditTrack, ...]
    tracks: tuple[TrackChange, ...]
    warnings: tuple[str, ...]


def check_shift(offset_us: int) -> None:
    """Raise ``ValueError`` unless ``offset_us`` is a shift tunedex makes."""
    if offset_us == 0:
        raise ValueError("the shift must not be zero")
    if abs(offset_us) > MAX_SHIFT_US:
        raise ValueError(f"the shift must be at most {MAX_SHIFT_US // 1000} ms either way")


def format_shift(offset_us: int) -> str:
    """A shift for people, in milliseconds with its sign: ``+26 ms``, ``-25.057 ms``."""
    sign = "-" if offset_us < 0 else "+"
    whole, micro = divmod(abs(offset_us), 1000)
    fraction = f".{micro:03}".rstrip("0") if micro else ""
    return f"{sign}{whole}{fraction} ms"


def plan_shift(tracks: Iterable[Track], offset_us: int) -> ShiftPlan:
    """Edits moving the times of ``tracks`` by ``offset_us``, on whatever timeline they are."""
    check_shift(offset_us)
    operations: list[EditTrack] = []
    changes: list[TrackChange] = []
    started_at_zero = loops_dropped = markers_dropped = 0
    for track in sorted(tracks, key=lambda t: t.path):
        if not has_times(track):
            continue
        moved = move_times(track.cues, track.beatgrid, offset_us)
        shifted = dataclasses.replace(track, cues=moved.cues, beatgrid=moved.beatgrid)
        fields = diff_tracks(track, shifted, _TIME_FIELDS)
        if not fields:
            continue
        started_at_zero += moved.started_at_zero
        loops_dropped += moved.loops_dropped
        markers_dropped += moved.markers_dropped
        operations.append(EditTrack(shifted))
        changes.append(
            TrackChange(
                change="updated",
                track_id=track.id,
                path=track.path,
                name=display_name(track),
                fields=fields,
            )
        )
    warnings = [
        text
        for count, text in (
            (started_at_zero, f"{_cues(started_at_zero)} would start before 0, so start at 0"),
            (loops_dropped, f"{_loops(loops_dropped)} would end at 0 or before, so are dropped"),
            (
                markers_dropped,
                f"{markers_dropped} grid markers would reach the next one, so are dropped",
            ),
        )
        if count
    ]
    return ShiftPlan(operations=tuple(operations), tracks=tuple(changes), warnings=tuple(warnings))


def _cues(count: int) -> str:
    return "1 cue" if count == 1 else f"{count} cues"


def _loops(count: int) -> str:
    return "1 loop" if count == 1 else f"{count} loops"
