import itertools

from hypothesis import given
from hypothesis import strategies as st

from support.mixxx import beat_grid, beat_map
from tunedex.adapters.mixxx.beats import (
    BEAT_GRID,
    BEAT_MAP,
    decode_grid,
    decode_map,
    encode_grid,
    encode_map,
    grid_from_mixxx,
    grid_to_mixxx,
)
from tunedex.adapters.mixxx.keys import encode_key_map, key_from_id, key_to_id
from tunedex.model.beatgrid import BeatGrid, BeatMarker

RATE = 44100


def test_grid_round_trip() -> None:
    grid = BeatGrid(markers=(BeatMarker(position_us=500_000, bpm=128.0),))

    version, blob = grid_to_mixxx(grid, RATE, None) or ("", b"")

    assert version == BEAT_GRID
    assert grid_from_mixxx(version, blob, RATE) == grid


@given(
    bpm=st.floats(min_value=40, max_value=300, allow_nan=False),
    frame=st.integers(min_value=0, max_value=2**31 - 1),
)
def test_grid_message_round_trip(bpm: float, frame: int) -> None:
    assert decode_grid(encode_grid(bpm, frame)) == (bpm, frame)


def test_messages_readable_by_the_independent_encoding() -> None:
    # The test encoder writes no source fields; both decode the same way.
    assert decode_grid(encode_grid(128.0, 22050)) == decode_grid(beat_grid(128.0, 22050))
    assert decode_map(encode_map([0, 100, 200])) == decode_map(beat_map([0, 100, 200]))


def test_map_round_trip() -> None:
    grid = BeatGrid(
        markers=(
            BeatMarker(position_us=0, bpm=120.0),
            BeatMarker(position_us=8_000_000, bpm=125.0, beat=1),
        )
    )

    version, blob = grid_to_mixxx(grid, RATE, 20 * RATE) or ("", b"")

    assert version == BEAT_MAP
    assert grid_from_mixxx(version, blob, RATE) == grid


def test_map_needs_a_duration() -> None:
    grid = BeatGrid(
        markers=(BeatMarker(position_us=0, bpm=120.0), BeatMarker(position_us=8_000_000, bpm=125.0))
    )
    assert grid_to_mixxx(grid, RATE, None) is None


def test_key_ids_round_trip() -> None:
    for key_id in range(1, 25):
        key = key_from_id(key_id)
        assert key is not None and key_to_id(key) == key_id


def test_key_map_matches_mixxx() -> None:
    # A blob Mixxx 2.5.6 wrote for E minor (2m) read from tags (source 1).
    assert encode_key_map(17, "2m", source=1) == bytes.fromhex("08111202326D2001")


def test_markers_that_continue_the_grid_become_one() -> None:
    # Rekordbox's two TEMPO markers for Boddika - Steam: 0.180 s beat 1, 0.658 s beat 2.
    grid = BeatGrid(
        markers=(
            BeatMarker(position_us=180_000, bpm=125.69, beat=1),
            BeatMarker(position_us=658_000, bpm=125.69, beat=2),
        )
    )

    version, blob = grid_to_mixxx(grid, RATE, 60 * RATE) or ("", b"")

    assert version == BEAT_GRID
    assert decode_grid(blob) == (125.69, round(0.180 * RATE))


def test_no_beat_just_before_the_next_marker() -> None:
    # The first grid predicts a beat at 1.000 s, 3 ms before the tempo change at 1.003 s.
    grid = BeatGrid(
        markers=(
            BeatMarker(position_us=0, bpm=120.0),
            BeatMarker(position_us=503_000, bpm=125.0, beat=2),
        )
    )

    version, blob = grid_to_mixxx(grid, RATE, 3 * RATE) or ("", b"")

    assert version == BEAT_MAP
    frames = decode_map(blob)
    assert frames[:3] == [0, round(0.503 * RATE), round((0.503 + 0.48) * RATE)]
    assert min(b - a for a, b in itertools.pairwise(frames)) > 0.4 * RATE
