"""Mixxx times moved onto each file's own timeline."""

import contextlib
import dataclasses
import sqlite3
import sys
from pathlib import Path

import pytest

from support.mixxx import HOT_CUE, MixxxDatabase, beat_grid
from support.mp3 import mp3
from tunedex.adapters.contract import ReadResult, WriteOptions, WritePlan
from tunedex.adapters.mixxx import MixxxAdapter
from tunedex.model.library import Library
from tunedex.model.track import Track
from tunedex.timing.table import Reason

RATE = 44100
WRITER = MixxxAdapter(running=lambda: False)
LINUX_OR_WINDOWS = pytest.mark.skipif(
    sys.platform == "darwin", reason="Mixxx's offsets are not measured there"
)


def samples(us: int) -> int:
    """Mixxx's engine sample position: frames times two channels."""
    return round(us * RATE / 1_000_000) * 2


def audio(folder: Path, name: str, **options: str) -> str:
    path = folder / name
    path.write_bytes(mp3(**options))  # pyright: ignore[reportArgumentType]
    return path.as_posix()


def read(tmp_path: Path, *files: str) -> tuple[ReadResult, dict[str, Track]]:
    database = MixxxDatabase(tmp_path / "profile" / "mixxxdb.sqlite")
    for path in files:
        track = database.add_track(path)
        database.add_cue(track, HOT_CUE, samples(1_000_000), hotcue=0)
        database.set_beats(track, beat_grid(120.0, samples(500_000) // 2))
    database.close()
    result = MixxxAdapter().read(database.path.parent)
    return result, {Path(t.path_origin).name: t for t in result.library.tracks.values()}


@LINUX_OR_WINDOWS
def test_mp3_with_a_lame_header(tmp_path: Path) -> None:
    result, tracks = read(
        tmp_path, audio(tmp_path, "lame.mp3"), audio(tmp_path, "plain.mp3", tag="none")
    )

    lame, plain = tracks["lame.mp3"], tracks["plain.mp3"]
    assert lame.cues[0].start_us == 1_000_000 - 25_057
    assert lame.beatgrid is not None
    assert lame.beatgrid.markers[0].position_us == 500_000 - 25_057
    assert plain.cues[0].start_us == 1_000_000
    assert {c.reason for c in result.timing.values()} == {None}


def test_macos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")

    result, tracks = read(tmp_path, audio(tmp_path, "lame.mp3"))

    assert tracks["lame.mp3"].cues[0].start_us == 1_000_000
    (found,) = result.timing.values()
    assert (found.reason, found.detail) == (Reason.UNMEASURED_PLATFORM, "Mixxx on macOS")


# Writing

LAME_CUE = 90_410  # 1,025,057 µs at 44.1 kHz, as frames times two channels


def stored_cue(database: Path) -> float:
    with contextlib.closing(sqlite3.connect(database)) as db:
        (position,) = db.execute("SELECT position FROM cues WHERE type = ?", (HOT_CUE,)).fetchone()
    return position


def lame_profile(tmp_path: Path) -> tuple[Path, Library]:
    """A Mixxx profile with a hot cue at 1,025,057 µs on an MP3 with a LAME header."""
    database = MixxxDatabase(tmp_path / "profile" / "mixxxdb.sqlite")
    track = database.add_track(audio(tmp_path, "lame.mp3"))
    database.add_cue(track, HOT_CUE, LAME_CUE, hotcue=0)
    database.close()
    return database.path, WRITER.read(database.path.parent).library


def write(library: Library, database: Path) -> WritePlan:
    plan = WRITER.plan_write(library, database.parent, WriteOptions())
    for change in plan.changes:
        change.path.write_bytes(change.content)
    return plan


def with_cue(library: Library, start_us: int, timeline: str = "file") -> Library:
    (track,) = library.tracks.values()
    cue = dataclasses.replace(track.cues[0], start_us=start_us)
    return Library.build([dataclasses.replace(track, cues=(cue,), timeline=timeline)])


@LINUX_OR_WINDOWS
def test_round_trip(tmp_path: Path) -> None:
    database, library = lame_profile(tmp_path)
    assert next(iter(library.tracks.values())).cues[0].start_us == 1_000_000

    plan = write(library, database)

    assert plan.changes == ()
    assert stored_cue(database) == LAME_CUE


@LINUX_OR_WINDOWS
def test_track_on_the_file_timeline(tmp_path: Path) -> None:
    database, library = lame_profile(tmp_path)

    plan = write(with_cue(library, 2_000_000), database)

    assert abs(stored_cue(database) - (2_025_057 * RATE * 2 / 1_000_000)) <= 1
    assert [c.reason for c in plan.timing.values()] == [None]
    assert plan.view is not None
    (track,) = plan.view.tracks.values()
    assert track.cues[0].start_us == 2_000_000


@LINUX_OR_WINDOWS
def test_track_on_mixxx_timeline(tmp_path: Path) -> None:
    database, library = lame_profile(tmp_path)

    write(with_cue(library, 2_025_057, timeline="mixxx"), database)

    assert abs(stored_cue(database) - (2_025_057 * RATE * 2 / 1_000_000)) <= 1
