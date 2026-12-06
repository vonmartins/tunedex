"""Timing correction through the engine: imports rebase old times, exports keep them."""

import contextlib
import dataclasses
import sqlite3
import sys
from pathlib import Path

import pytest

from support.mixxx import HOT_CUE, MixxxDatabase
from support.mp3 import mp3
from tunedex.adapters.mixxx import MixxxAdapter
from tunedex.model.track import Track
from tunedex.planning import Engine, assume_yes
from tunedex.store import Store
from tunedex.store.operations import RecordSourceValues
from tunedex.timing.convert import move_values

pytestmark = pytest.mark.skipif(
    sys.platform == "darwin", reason="Mixxx's offsets are not measured there"
)

MIXXX = MixxxAdapter(running=lambda: False)
LAME_CUE = 90_410  # 1,025,057 µs at 44.1 kHz, as frames times two channels
OFFSET_US = 25_057  # 1105 samples at 44.1 kHz


@pytest.fixture
def profile(tmp_path: Path) -> Path:
    """A Mixxx profile with a hot cue at 1,025,057 µs on an MP3 with a LAME header."""
    music = tmp_path / "music"
    music.mkdir()
    (music / "lame.mp3").write_bytes(mp3())
    database = MixxxDatabase(tmp_path / "profile" / "mixxxdb.sqlite")
    track = database.add_track((music / "lame.mp3").as_posix())
    database.add_cue(track, HOT_CUE, LAME_CUE, hotcue=0)
    database.close()
    return database.path.parent


def imported(engine: Engine, profile: Path) -> None:
    assert engine.apply(engine.plan_import(MIXXX, profile), assume_yes).status == "applied"


def only_track(store: Store) -> Track:
    (track,) = store.list_tracks()
    return track


def as_before_correction(store: Store, profile: Path, cue_us: int = 1_025_057) -> None:
    """Make the imported track look as an import before timing correction left it."""
    track = only_track(store)
    ((source, base),) = [
        (name, values[track.id])
        for name in store_sources(store)
        if track.id in (values := store.source_values(name))
    ]
    cue = dataclasses.replace(track.cues[0], start_us=cue_us)
    store.update_track(dataclasses.replace(track, cues=(cue,), timeline="mixxx"))
    store.apply_operations([RecordSourceValues(track.id, source, move_values(base, OFFSET_US))])


def store_sources(store: Store) -> list[str]:
    return [s.name for s in store.sources()]


def stored_cue(profile: Path) -> float:
    with contextlib.closing(sqlite3.connect(profile / "mixxxdb.sqlite")) as db:
        (position,) = db.execute("SELECT position FROM cues WHERE type = ?", (HOT_CUE,)).fetchone()
    return position


def test_import_records_the_offset(engine: Engine, store: Store, profile: Path) -> None:
    imported(engine, profile)

    track = only_track(store)
    assert (track.cues[0].start_us, track.timeline) == (1_000_000, "file")
    (source,) = store_sources(store)
    assert store.source_timing(source) == {
        track.id: {
            "case": "mp3_lame",
            "samples": 1105,
            "sample_rate": 44100,
            "table": 1,
            "reason": None,
        }
    }
    assert engine.plan_import(MIXXX, profile).empty


def test_library_from_before_timing_correction(engine: Engine, store: Store, profile: Path) -> None:
    imported(engine, profile)
    as_before_correction(store, profile)

    plan = engine.plan_import(MIXXX, profile)

    assert (plan.tracks, plan.conflicts, plan.rebased) == ((), (), 1)
    engine.apply(plan, assume_yes)
    track = only_track(store)
    assert (track.cues[0].start_us, track.timeline) == (1_000_000, "file")
    assert engine.plan_import(MIXXX, profile).empty


def test_cue_changed_in_tunedex_meanwhile(engine: Engine, store: Store, profile: Path) -> None:
    imported(engine, profile)
    as_before_correction(store, profile, cue_us=1_035_057)

    plan = engine.plan_import(MIXXX, profile)

    assert plan.conflicts == ()
    engine.apply(plan, assume_yes)
    track = only_track(store)
    assert (track.cues[0].start_us, track.timeline) == (1_010_000, "file")


def test_export_of_a_library_from_before_timing_correction(
    engine: Engine, store: Store, profile: Path
) -> None:
    imported(engine, profile)
    as_before_correction(store, profile)

    plan = engine.plan_export(MIXXX, profile)

    assert (plan.tracks, plan.conflicts) == ((), ())
    engine.apply(plan, assume_yes)
    assert stored_cue(profile) == LAME_CUE


def test_export_after_an_edit(engine: Engine, store: Store, profile: Path) -> None:
    imported(engine, profile)
    track = only_track(store)
    cue = dataclasses.replace(track.cues[0], start_us=2_000_000)
    store.update_track(dataclasses.replace(track, cues=(cue,)))

    plan = engine.plan_export(MIXXX, profile)
    engine.apply(plan, assume_yes)

    assert plan.timing is not None
    assert (plan.timing.corrected, plan.timing.not_corrected) == (1, {})
    assert abs(stored_cue(profile) - 2_025_057 * 44_100 * 2 / 1_000_000) <= 1
    assert engine.plan_import(MIXXX, profile).empty
