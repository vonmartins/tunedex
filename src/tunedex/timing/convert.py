"""Moving a track's cue, loop and grid times by a fixed amount, keeping them valid."""

import dataclasses
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from tunedex.model.beatgrid import BeatGrid, BeatMarker
from tunedex.model.cue import Cue, CueKind
from tunedex.model.encoding import to_json
from tunedex.model.unmapped import JSONValue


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


def move_values(values: Mapping[str, JSONValue], delta_us: int) -> dict[str, JSONValue]:
    """Field values as canonical JSON (a merge base) with their times moved like ``move_times``.

    Only ``cues`` and ``beatgrid`` change; values that do not decode are kept as they are.
    """
    moved = dict(values)
    if delta_us == 0:
        return moved
    try:
        cues = tuple(_cue(c) for c in _list(values.get("cues")))
        grid = _grid(values.get("beatgrid"))
    except (KeyError, TypeError, ValueError):  # ValidationError is a ValueError
        return moved
    result = move_times(cues, grid, delta_us)
    if "cues" in values:
        moved["cues"] = to_json(result.cues)
    if "beatgrid" in values:
        moved["beatgrid"] = to_json(result.beatgrid)
    return moved


def _list(value: JSONValue) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise TypeError("not a list")
    return value


def _cue(value: Any) -> Cue:
    return Cue(
        kind=CueKind(value["kind"]),
        start_us=value["start_us"],
        slot=value.get("slot"),
        name=value.get("name"),
        color=value.get("color"),
        end_us=value.get("end_us"),
        active=value.get("active", False),
        unmapped=value.get("unmapped") or {},
    )


def _grid(value: JSONValue) -> BeatGrid | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise TypeError("not an object")
    markers = tuple(
        BeatMarker(position_us=m["position_us"], bpm=m["bpm"], beat=m.get("beat", 1))
        for m in _list(value["markers"])
    )
    return BeatGrid(markers=markers)
