"""Moving cue, loop and grid times while keeping them valid."""

from hypothesis import given
from hypothesis import strategies as st

from tunedex.model.beatgrid import BeatGrid, BeatMarker
from tunedex.model.cue import Cue, CueKind
from tunedex.timing.convert import move_times

LAME_44_REKORDBOX = 50_113


def hot(start: int, slot: int = 0) -> Cue:
    return Cue(kind=CueKind.HOT, start_us=start, slot=slot)


def loop(start: int, end: int) -> Cue:
    return Cue(kind=CueKind.LOOP, start_us=start, end_us=end)


def grid(*markers: tuple[int, float, int]) -> BeatGrid:
    return BeatGrid(markers=tuple(BeatMarker(position_us=p, bpm=b, beat=n) for p, b, n in markers))


def test_rekordbox_cue() -> None:
    moved = move_times((hot(1_050_000),), None, -LAME_44_REKORDBOX)

    assert moved.cues == (hot(999_887),)


def test_grid_marker_near_the_start() -> None:
    moved = move_times((), grid((30_000, 120.0, 1)), -LAME_44_REKORDBOX)

    assert moved.beatgrid == grid((479_887, 120.0, 2))


def test_marker_moving_a_whole_bar_wraps_the_beat() -> None:
    moved = move_times((), grid((10_000, 120.0, 4)), -20_000)

    assert moved.beatgrid == grid((490_000, 120.0, 1))


def test_cue_before_zero_starts_at_zero() -> None:
    moved = move_times((hot(10_000), hot(500_000, slot=1)), None, -26_000)

    assert moved.cues == (hot(0), hot(474_000, slot=1))
    assert moved.started_at_zero == 1


def test_loop_ending_at_or_before_zero_is_dropped() -> None:
    moved = move_times((loop(0, 20_000), loop(10_000, 26_000), loop(10_000, 40_000)), None, -26_000)

    assert moved.cues == (loop(0, 14_000),)
    assert (moved.loops_dropped, moved.started_at_zero) == (2, 1)


def test_marker_moved_past_the_next_one_is_dropped() -> None:
    moved = move_times((), grid((10_000, 60.0, 1), (500_000, 120.0, 1)), -20_000)

    assert moved.beatgrid == grid((480_000, 120.0, 1))
    assert moved.markers_dropped == 1


def test_nothing_to_move() -> None:
    cues = (hot(100),)

    assert move_times(cues, None, 0).cues is cues


times = st.integers(min_value=1_000_000, max_value=600_000_000)


@given(
    starts=st.lists(times, min_size=1, max_size=8, unique=True),
    marker=times,
    delta=st.integers(min_value=-999_999, max_value=999_999),
)
def test_moving_there_and_back_returns_the_original(
    starts: list[int], marker: int, delta: int
) -> None:
    cues = tuple(hot(start, slot=n) for n, start in enumerate(starts))
    beatgrid = grid((marker, 128.0, 3))

    there = move_times(cues, beatgrid, delta)
    back = move_times(there.cues, there.beatgrid, -delta)

    assert (back.cues, back.beatgrid) == (cues, beatgrid)
    assert there.started_at_zero == there.loops_dropped == 0
