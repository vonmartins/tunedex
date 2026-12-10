"""The enrich state of each track in the library (specs/library-model, metadata-enrich)."""

import dataclasses
import datetime
import sqlite3
from pathlib import Path

from support.store import old_database
from tunedex.model.enrich import EnrichOutcome, EnrichState
from tunedex.model.library import Library
from tunedex.model.track import Track
from tunedex.store import Store
from tunedex.store.operations import RecordEnrichState

WHEN = datetime.datetime(2026, 12, 9, 10, 15, tzinfo=datetime.UTC)
STATE = EnrichState(
    outcome=EnrichOutcome.RECOGNIZED,
    tried_at=WHEN,
    acoustid_id="9e0f2c6b-0d5a-4c1e-8a4b-3f2d1e0c9b8a",
    acoustid_score=0.972,
    recording_id="5b11f4ce-a62d-471e-81fc-a69a8278c7da",
    release_id=None,
)


def rows(path: Path) -> list[tuple[object, ...]]:
    with sqlite3.connect(path) as db:
        return db.execute("SELECT track_id, outcome FROM enrich_state").fetchall()


def test_round_trip(tmp_path: Path) -> None:
    track = Track(path_origin="/music/a.mp3", enrich=STATE)
    plain = Track(path_origin="/music/b.mp3")
    with Store.open(tmp_path / "library.db") as store:
        store.replace_library(Library.build([track, plain], ()))

        assert store.get_track(track.id).enrich == STATE
        assert store.get_track(plain.id).enrich is None
        assert store.load_library().tracks[track.id].enrich == STATE


def test_update_and_clear(tmp_path: Path) -> None:
    track = Track(path_origin="/music/a.mp3", enrich=STATE)
    failed = EnrichState(outcome=EnrichOutcome.FAILED, tried_at=WHEN, fingerprint=False)
    with Store.open(tmp_path / "library.db") as store:
        store.add_track(track)
        store.update_track(dataclasses.replace(track, enrich=failed))
        assert store.get_track(track.id).enrich == failed

        store.update_track(dataclasses.replace(track, enrich=None))
        assert store.get_track(track.id).enrich is None
    assert rows(tmp_path / "library.db") == []


def test_removed_with_its_track(tmp_path: Path) -> None:
    track = Track(path_origin="/music/a.mp3", enrich=STATE)
    with Store.open(tmp_path / "library.db") as store:
        store.add_track(track)
        store.replace_library(Library.build([], ()))
    assert rows(tmp_path / "library.db") == []


def test_upgrade_from_version_eight(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    track = Track(path_origin="/music/a.mp3", title="A")
    old_database(path, 8, [track])

    with Store.open(path) as store:
        assert store.get_track(track.id).enrich is None
        store.update_track(dataclasses.replace(track, enrich=STATE))
        assert store.get_track(track.id).enrich == STATE


def test_record_enrich_state_writes_only_the_state(tmp_path: Path) -> None:
    track = Track(path_origin="/music/a.mp3", title="A", tags=("peak",))
    with Store.open(tmp_path / "library.db") as store:
        store.add_track(track)
        revision = store.revision()

        store.apply_operations([RecordEnrichState(track.id, STATE)])

        assert store.get_track(track.id) == dataclasses.replace(track, enrich=STATE)
        assert store.revision() > revision
        later = EnrichState(outcome=EnrichOutcome.NOT_RECOGNIZED, tried_at=WHEN)
        store.apply_operations([RecordEnrichState(track.id, later)])
        assert store.get_track(track.id).enrich == later
