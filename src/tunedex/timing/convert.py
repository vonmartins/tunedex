"""Moving a track's cue, loop and grid times by a fixed amount, keeping them valid."""

import dataclasses
import math
from dataclasses import dataclass

from tunedex.model.beatgrid import BeatGrid, BeatMarker
from tunedex.model.cue import Cue, CueKind


@dataclass(frozen=True, slots=True)
class Moved:
    """Cues and grid after a move, and what had to change to keep them valid."""

    cues: tuple[Cue, ...]
    beatgrid: BeatGrid | None
    started_at_zero: int = 0
    """Cues and loops that would have started before 0, and start at 0."""
    loops_dropped: int = 0
    """Loops that would have ended at 0 or before."""
    markers_dropped: int = 0
    """Grid markers that ended up on or after the next one, which follows them."""


def move_times(cues: tuple[Cue, ...], beatgrid: BeatGrid | None, delta_us: int) -> Moved:
    """``cues`` and ``beatgrid`` with every time moved by ``delta_us`` (negative: earlier).

    A cue that would start before 0 starts at 0. A loop that would end at 0 or before is
    dropped. A grid marker that would fall before 0 moves forward by whole beats at its
    BPM, keeping its place in the bar.
    """
    if delta_us == 0:
        return Moved(cues, beatgrid)
    moved: list[Cue] = []
    started_at_zero = loops_dropped = 0
    for cue in cues:
        end = None if cue.end_us is None else cue.end_us + delta_us
        if cue.kind is CueKind.LOOP and end is not None and end <= 0:
            loops_dropped += 1
            continue
        start = cue.start_us + delta_us
        if start < 0:
            started_at_zero += 1
            start = 0
        moved.append(dataclasses.replace(cue, start_us=start, end_us=end))
    grid, markers_dropped = _move_grid(beatgrid, delta_us)
    return Moved(tuple(moved), grid, started_at_zero, loops_dropped, markers_dropped)


def _move_grid(beatgrid: BeatGrid | None, delta_us: int) -> tuple[BeatGrid | None, int]:
    if beatgrid is None:
        return None, 0
    markers = [_move_marker(marker, delta_us) for marker in beatgrid.markers]
    # A marker moved forward past the next one is covered by it.
    kept = [m for m, after in zip(markers, [*markers[1:], None], strict=True)
            if after is None or m.position_us < after.position_us]  # fmt: skip
    return BeatGrid(markers=tuple(kept)), len(markers) - len(kept)


def _move_marker(marker: BeatMarker, delta_us: int) -> BeatMarker:
    position = marker.position_us + delta_us
    if position >= 0:
        return dataclasses.replace(marker, position_us=position)
    period_us = 60_000_000 / marker.bpm
    beats = math.ceil(-position / period_us)
    forward = round(position + beats * period_us)
    if forward < 0:  # rounding
        beats += 1
        forward = round(position + beats * period_us)
    beat = (marker.beat - 1 + beats) % 4 + 1
    return dataclasses.replace(marker, position_us=forward, beat=beat)
