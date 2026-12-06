"""The timeline of each track's times, and the timing correction recorded per source."""

import datetime
import json
import sqlite3
from pathlib import Path

import pytest

from support.store import old_database
from tunedex.model.beatgrid import BeatGrid, BeatMarker
from tunedex.model.cue import Cue, CueKind
from tunedex.model.errors import ValidationError
from tunedex.model.library import Library
from tunedex.model.track import Track
from tunedex.model.unmapped import JSONValue
from tunedex.store import Store
from tunedex.store.operations import RecordSourceValues, RegisterSource

CUE = Cue(kind=CueKind.HOT, start_us=1_025_057, slot=0)
GRID = BeatGrid(markers=(BeatMarker(position_us=500_000, bpm=128.0),))


def test_new_track_is_on_the_file_timeline() -> None:
    assert Track(path_origin="/music/a.mp3").timeline == "file"


def test_unknown_timeline_rejected() -> None:
    with pytest.raises(ValidationError, match="timeline"):
        Track(path_origin="/music/a.mp3", timeline="serato")


def test_timeline_round_trip(tmp_path: Path) -> None:
    track = Track(path_origin="/music/a.mp3", cues=(CUE,), timeline="mixxx")
    with Store.open(tmp_path / "library.db") as store:
        store.replace_library(Library.build([track], ()))

        assert store.get_track(track.id).timeline == "mixxx"


def test_source_timing_round_trip(tmp_path: Path) -> None:
    track = Track(path_origin="/music/a.mp3")
    timing: dict[str, JSONValue] = {
        "case": "mp3_lame",
        "samples": 2210,
        "sample_rate": 44100,
        "table": 1,
    }
    imported = datetime.datetime(2026, 12, 6, tzinfo=datetime.UTC)
    with Store.open(tmp_path / "library.db") as store:
        store.replace_library(Library.build([track], ()))
        store.apply_operations(
            [
                RegisterSource("rekordbox-abc", imported),
                RecordSourceValues(track.id, "rekordbox-abc", {}, timing=timing),
            ]
        )
        assert store.source_timing("rekordbox-abc") == {track.id: timing}

        store.apply_operations([RecordSourceValues(track.id, "rekordbox-abc", {})])
        assert store.source_timing("rekordbox-abc") == {}


def test_upgrade_marks_times_read_from_apps(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    from_mixxx = Track(path_origin="/music/a.mp3", cues=(CUE,))
    from_rekordbox = Track(path_origin="/music/b.mp3", beatgrid=GRID)
    from_both = Track(path_origin="/music/c.mp3", cues=(CUE,))
    no_times = Track(path_origin="/music/d.mp3")
    from_scan = Track(path_origin="/music/e.mp3", cues=(CUE,))
    old_database(path, 7, [from_mixxx, from_rekordbox, from_both, no_times, from_scan])
    _sources(
        path,
        {
            "mixxx-111": [from_mixxx, from_both, no_times],
            "rekordbox-222": [from_rekordbox, from_both],
            "folder-333": [from_scan],
        },
    )

    with Store.open(path) as store:
        timelines = {t.path_origin: t.timeline for t in store.list_tracks()}

    assert timelines == {
        "/music/a.mp3": "mixxx",
        "/music/b.mp3": "rekordbox",
        "/music/c.mp3": "mixxx",
        "/music/d.mp3": "file",
        "/music/e.mp3": "file",
    }


def _sources(path: Path, sources: dict[str, list[Track]]) -> None:
    with sqlite3.connect(path) as db:
        for name, tracks in sources.items():
            db.execute(
                "INSERT INTO sources (name, imported_at) VALUES (?, ?)", (name, "2026-11-01")
            )
            db.executemany(
                "INSERT INTO source_values (source, track_id, field_values) VALUES (?, ?, ?)",
                [(name, str(t.id), json.dumps({})) for t in tracks],
            )
