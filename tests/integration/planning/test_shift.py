"""Shifting the times of chosen tracks by hand (specs/timing-shift)."""

from pathlib import Path

import pytest

from tunedex.model.beatgrid import BeatGrid, BeatMarker
from tunedex.model.cue import Cue, CueKind
from tunedex.model.track import Track
from tunedex.planning import Engine, assume_yes
from tunedex.planning.shifting import format_shift
from tunedex.query import parse_where
from tunedex.snapshots import SnapshotStore
from tunedex.store import Store

CUES = (
    Cue(kind=CueKind.HOT, start_us=1_000_000, slot=0),
    Cue(kind=CueKind.HOT, start_us=5_000_000, slot=1),
)
GRID = BeatGrid(markers=(BeatMarker(position_us=500_000, bpm=128.0),))


def add(store: Store, path: str, **fields: object) -> Track:
    track = Track(path_origin=path, **fields)  # pyright: ignore[reportArgumentType]
    store.add_track(track)
    return track


def test_plan_only(engine: Engine, store: Store, tmp_path: Path) -> None:
    audio = tmp_path / "a.mp3"
    audio.write_bytes(b"audio")
    track = add(store, str(audio), cues=CUES)

    plan = engine.plan_shift(26_000)

    ((change,),) = [[f for f in c.fields] for c in plan.tracks]
    assert (change.field, change.before, change.after) == (
        "cues",
        CUES,
        tuple(Cue(kind=c.kind, start_us=c.start_us + 26_000, slot=c.slot) for c in CUES),
    )
    assert plan.title == "shift times by +26 ms"
    assert store.get_track(track.id) == track


def test_applied(engine: Engine, store: Store, snapshots: SnapshotStore, tmp_path: Path) -> None:
    audio = tmp_path / "a.mp3"
    audio.write_bytes(b"audio")
    track = add(store, str(audio), cues=CUES)

    result = engine.apply(engine.plan_shift(26_000), assume_yes)

    assert result.status == "applied"
    assert [c.start_us for c in store.get_track(track.id).cues] == [1_026_000, 5_026_000]
    assert len(snapshots.list("library")) == 1
    assert audio.read_bytes() == b"audio"


def test_fractional_amount(engine: Engine, store: Store) -> None:
    track = add(store, "/music/a.mp3", cues=CUES, beatgrid=GRID)

    engine.apply(engine.plan_shift(-25_057), assume_yes)

    shifted = store.get_track(track.id)
    assert [c.start_us for c in shifted.cues] == [974_943, 4_974_943]
    assert shifted.beatgrid == BeatGrid(markers=(BeatMarker(position_us=474_943, bpm=128.0),))


@pytest.mark.parametrize("offset_us", [0, 2_500_000, -1_000_001])
def test_amount_refused(engine: Engine, store: Store, offset_us: int) -> None:
    add(store, "/music/a.mp3", cues=CUES)

    with pytest.raises(ValueError, match="shift"):
        engine.plan_shift(offset_us)


def test_filtered(engine: Engine, store: Store) -> None:
    for n in range(3):
        add(store, f"/music/r{n}.mp3", artist="Rødhåd", beatgrid=GRID)
    add(store, "/music/r-bare.mp3", artist="Rødhåd")
    add(store, "/music/other.mp3", artist="Other", beatgrid=GRID)

    plan = engine.plan_shift(26_000, where=[parse_where("artist=Rødhåd")])

    assert [c.path for c in plan.tracks] == ["/music/r0.mp3", "/music/r1.mp3", "/music/r2.mp3"]


def test_cue_near_the_start(engine: Engine, store: Store) -> None:
    add(store, "/music/a.mp3", cues=(Cue(kind=CueKind.HOT, start_us=10_000, slot=0),))

    plan = engine.plan_shift(-26_000)

    assert plan.tracks[0].fields[0].after == (Cue(kind=CueKind.HOT, start_us=0, slot=0),)
    assert plan.warnings == ("1 cue would start before 0, so start at 0",)


def test_timeline_kept(engine: Engine, store: Store) -> None:
    track = add(store, "/music/a.mp3", cues=CUES, timeline="mixxx")

    engine.apply(engine.plan_shift(10_000), assume_yes)

    shifted = store.get_track(track.id)
    assert ([c.start_us for c in shifted.cues], shifted.timeline) == (
        [1_010_000, 5_010_000],
        "mixxx",
    )


def test_nothing_to_shift(engine: Engine, store: Store) -> None:
    add(store, "/music/a.mp3")

    assert engine.plan_shift(26_000).empty


@pytest.mark.parametrize(
    ("offset_us", "text"),
    [(26_000, "+26 ms"), (-25_057, "-25.057 ms"), (1_500, "+1.5 ms"), (-1_000_000, "-1000 ms")],
)
def test_format_shift(offset_us: int, text: str) -> None:
    assert format_shift(offset_us) == text
