"""Adding and removing library folders (specs/library-folders)."""

from pathlib import Path

import pytest

from tunedex.model.paths import normalize_path
from tunedex.model.track import Track
from tunedex.planning import Engine, InvalidArgumentError, assume_yes, to_json
from tunedex.planning.model import LIBRARY_TARGET, FolderChange
from tunedex.snapshots import SnapshotStore
from tunedex.store import Store


def folder(tmp_path: Path, *parts: str) -> Path:
    path = tmp_path.joinpath(*parts)
    path.mkdir(parents=True, exist_ok=True)
    return path


def n(path: Path) -> str:
    return normalize_path(str(path))


def test_folder_added_and_undone(
    engine: Engine, store: Store, snapshots: SnapshotStore, tmp_path: Path
) -> None:
    music = folder(tmp_path, "music")

    plan = engine.plan_folders(add=[music])
    result = engine.apply(plan, assume_yes)

    assert plan.folders == (FolderChange("added", n(music)),)
    assert to_json(plan)["folders"] == [{"change": "added", "path": n(music)}]
    assert store.library_folders() == [n(music)]
    assert result.snapshot is not None and store.path is not None
    path = store.path
    store.close()
    snapshots.restore(snapshots.get(LIBRARY_TARGET, result.snapshot))
    with Store.open(path) as restored:
        assert restored.library_folders() == []


def test_folder_inside_a_library_folder(engine: Engine, tmp_path: Path) -> None:
    music = folder(tmp_path, "music")
    engine.apply(engine.plan_folders(add=[music]), assume_yes)

    with pytest.raises(InvalidArgumentError, match="inside the library folder"):
        engine.plan_folders(add=[folder(tmp_path, "music", "new")])
    with pytest.raises(InvalidArgumentError, match="already a library folder"):
        engine.plan_folders(add=[music])


def test_parent_folder_replaces_its_children(engine: Engine, store: Store, tmp_path: Path) -> None:
    house, techno = folder(tmp_path, "music", "house"), folder(tmp_path, "music", "techno")
    engine.apply(engine.plan_folders(add=[house, techno]), assume_yes)

    plan = engine.plan_folders(add=[tmp_path / "music"])
    engine.apply(plan, assume_yes)

    assert plan.folders == (
        FolderChange("removed", n(house)),
        FolderChange("removed", n(techno)),
        FolderChange("added", n(tmp_path / "music")),
    )
    assert store.library_folders() == [n(tmp_path / "music")]


def test_removed_folder_keeps_its_tracks(engine: Engine, store: Store, tmp_path: Path) -> None:
    music = folder(tmp_path, "music")
    store.add_track(Track(path_origin=str(music / "a.mp3")))
    engine.apply(engine.plan_folders(add=[music]), assume_yes)

    engine.apply(engine.plan_folders(remove=[music]), assume_yes)

    assert store.library_folders() == []
    assert [t.path for t in store.list_tracks()] == [n(music / "a.mp3")]


@pytest.mark.parametrize(
    ("add", "remove", "message"),
    [
        ((), (), "at least one folder"),
        (("nowhere",), (), "is not a folder"),
        ((), ("music",), "is not a library folder"),
    ],
)
def test_refused(
    engine: Engine, tmp_path: Path, add: tuple[str, ...], remove: tuple[str, ...], message: str
) -> None:
    with pytest.raises(InvalidArgumentError, match=message):
        engine.plan_folders(add=[tmp_path / p for p in add], remove=[tmp_path / p for p in remove])
