"""The enrich state follows its track (specs/library-model)."""

import datetime
import shutil
from pathlib import Path

from support.audio import tagged_copy
from support.mixxx import MixxxDatabase
from tunedex.adapters.mixxx import MixxxAdapter
from tunedex.model.enrich import EnrichOutcome, EnrichState
from tunedex.model.paths import normalize_path
from tunedex.model.track import Track
from tunedex.planning import Engine, assume_yes
from tunedex.planning.model import LIBRARY_TARGET, LibraryAction, Plan
from tunedex.snapshots import SnapshotStore
from tunedex.store import Store
from tunedex.store.operations import MergeTracks, RecordEnrichState

WHEN = datetime.datetime(2026, 12, 9, 10, 15, tzinfo=datetime.UTC)
NOT_RECOGNIZED = EnrichState(outcome=EnrichOutcome.NOT_RECOGNIZED, tried_at=WHEN)


def scanned(engine: Engine, store: Store, folder: Path) -> Track:
    engine.apply(engine.plan_scan(folder), assume_yes)
    (track,) = store.list_tracks()
    store.apply_operations([RecordEnrichState(track.id, NOT_RECOGNIZED)])
    return store.get_track(track.id)


def test_new_track_has_no_state(engine: Engine, store: Store, tmp_path: Path) -> None:
    tagged_copy(tmp_path / "music", "mp3", name="a.mp3", title="A")
    engine.apply(engine.plan_scan(tmp_path / "music"), assume_yes)
    assert [t.enrich for t in store.list_tracks()] == [None]


def test_rescan_keeps_it(engine: Engine, store: Store, tmp_path: Path) -> None:
    music = tmp_path / "music"
    tagged_copy(music, "mp3", name="a.mp3", title="A")
    track = scanned(engine, store, music)

    tagged_copy(music, "mp3", name="a.mp3", title="New title")
    engine.apply(engine.plan_scan(music), assume_yes)

    rescanned = store.get_track(track.id)
    assert rescanned.title == "New title"
    assert rescanned.enrich == NOT_RECOGNIZED


def test_rename_keeps_it(engine: Engine, store: Store, tmp_path: Path) -> None:
    music = tmp_path / "music"
    tagged_copy(music, "mp3", name="a.mp3", artist="Alpha", title="Rise")
    track = scanned(engine, store, music)

    engine.apply(engine.plan_rename(), assume_yes)

    renamed = store.get_track(track.id)
    assert renamed.path == normalize_path(str(music / "Alpha - Rise.mp3"))
    assert renamed.enrich == NOT_RECOGNIZED


def test_relocate_keeps_it(engine: Engine, store: Store, tmp_path: Path) -> None:
    music = tmp_path / "music"
    tagged_copy(music, "mp3", name="a.mp3", title="A")
    track = scanned(engine, store, music)
    shutil.move(music, tmp_path / "moved")

    engine.apply(engine.plan_relocate(tmp_path / "moved"), assume_yes)

    assert store.get_track(track.id).enrich == NOT_RECOGNIZED


def test_merge_keeps_the_kept_tracks_state(store: Store) -> None:
    failed = EnrichState(outcome=EnrichOutcome.FAILED, tried_at=WHEN, fingerprint=False)
    kept = Track(path_origin="/music/a.mp3", title="A", enrich=NOT_RECOGNIZED)
    merged = Track(path_origin="/music/b.mp3", title="A", enrich=failed)
    store.add_track(kept)
    store.add_track(merged)

    store.apply_operations([MergeTracks(kept, (merged.id,))])

    assert [(t.id, t.enrich) for t in store.list_tracks()] == [(kept.id, NOT_RECOGNIZED)]


def test_reimport_keeps_it(engine: Engine, store: Store, tmp_path: Path) -> None:
    database = MixxxDatabase(tmp_path / "profile" / "mixxxdb.sqlite")
    row = database.add_track("/music/a.mp3", title="A", bpm=124.0)
    engine.apply(engine.plan_import(MixxxAdapter(), database.path), assume_yes)
    (track,) = store.list_tracks()
    store.apply_operations([RecordEnrichState(track.id, NOT_RECOGNIZED)])

    database.db.execute("UPDATE library SET bpm = 126.0, title = 'B' WHERE id = ?", (row,))
    database.db.commit()
    engine.apply(engine.plan_import(MixxxAdapter(), database.path), assume_yes)

    reimported = store.get_track(track.id)
    assert (reimported.bpm, reimported.enrich) == (126.0, NOT_RECOGNIZED)


def test_snapshot_restore_brings_back_earlier_states(
    engine: Engine, store: Store, snapshots: SnapshotStore
) -> None:
    track = Track(path_origin="/music/a.mp3", title="A")
    store.add_track(track)
    plan = Plan(
        target=LIBRARY_TARGET,
        title="record",
        action=LibraryAction(
            operations=(RecordEnrichState(track.id, NOT_RECOGNIZED),),
            base_revision=store.revision(),
        ),
        tracks=(),
    )
    result = engine.apply(plan, assume_yes)
    assert store.get_track(track.id).enrich == NOT_RECOGNIZED

    path = store.path
    assert result.snapshot is not None and path is not None
    store.close()
    snapshots.restore(snapshots.get(LIBRARY_TARGET, result.snapshot))
    with Store.open(path) as restored:
        assert restored.get_track(track.id).enrich is None
