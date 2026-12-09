"""Editing tracks by hand through the engine (specs/track-editing)."""

from pathlib import Path
from typing import Any

import pytest

from support.audio import tagged_copy
from support.files import sha256
from tunedex.planning import (
    Engine,
    InvalidArgumentError,
    StaleTargetError,
    assume_yes,
    to_json,
)
from tunedex.planning.model import LIBRARY_TARGET
from tunedex.query import Selection
from tunedex.snapshots import SnapshotStore
from tunedex.store import Store


def ids(*tracks: Any) -> Selection:
    return Selection(tracks=tuple(str(t.id) for t in tracks))


def test_planned_edit_changes_nothing(
    engine: Engine, store: Store, library: dict[str, Any]
) -> None:
    revision, before = store.revision(), store.load_library()

    plan = engine.plan_edit(ids(library["a"], library["b"]), {"genre": "Techno"})

    assert [c.path for c in plan.tracks] == ["/music/a.mp3", "/music/b.mp3"]
    assert plan.title == "edit 2 tracks"
    assert (store.revision(), store.load_library()) == (revision, before)
    document: Any = to_json(plan)
    assert document["tracks"][0]["fields"] == [
        {"field": "genre", "before": None, "after": "Techno", "by": "edit"}
    ]


def test_applied_and_undone(
    engine: Engine, store: Store, snapshots: SnapshotStore, library: dict[str, Any]
) -> None:
    plan = engine.plan_edit(Selection(playlists=("House/Warm",)), {"year": 2024})
    result = engine.apply(plan, assume_yes)
    assert store.get_track(library["b"].id).year == 2024
    assert store.get_track(library["a"].id).year is None

    assert result.snapshot is not None and store.path is not None
    path = store.path
    store.close()
    snapshots.restore(snapshots.get(LIBRARY_TARGET, result.snapshot))
    with Store.open(path) as restored:
        assert restored.get_track(library["b"].id).year is None


def test_stale_plan(engine: Engine, store: Store, library: dict[str, Any]) -> None:
    plan = engine.plan_edit(ids(library["a"]), {"genre": "Techno"})
    engine.apply(engine.plan_edit(ids(library["b"]), {"genre": "House"}), assume_yes)
    with pytest.raises(StaleTargetError):
        engine.apply(plan, assume_yes)
    assert store.get_track(library["a"].id).genre is None


def test_audio_files_untouched(engine: Engine, store: Store, tmp_path: Path) -> None:
    music = tmp_path / "music"
    file = tagged_copy(music, "mp3", name="a.mp3", title="Old")
    engine.apply(engine.plan_scan(music), assume_yes)
    before = sha256(file)
    (track,) = store.list_tracks()

    engine.apply(engine.plan_edit(ids(track), {"title": "New"}), assume_yes)

    assert store.get_track(track.id).title == "New"
    assert sha256(file) == before


def test_no_selection_refused(engine: Engine, library: dict[str, Any]) -> None:
    with pytest.raises(InvalidArgumentError, match="choose the tracks"):
        engine.plan_edit(Selection(), {"genre": "Techno"})


def test_bad_value_refused(engine: Engine, library: dict[str, Any]) -> None:
    with pytest.raises(InvalidArgumentError, match="key"):
        engine.plan_edit(ids(library["a"]), {"key": "H minor"})
