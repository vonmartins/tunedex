"""Adding and removing library folders (specs/library-folders)."""

from pathlib import Path

import pytest

from tunedex.model.paths import normalize_path
from tunedex.model.track import Track
from tunedex.planning import Engine, InvalidArgumentError, assume_yes, render_text, to_json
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
        FolderChange("main", n(tmp_path / "music")),
    )
    assert store.library_folders() == [n(tmp_path / "music")]
    assert store.main_library_folder() == n(tmp_path / "music")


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


def test_first_folder_is_main(engine: Engine, store: Store, tmp_path: Path) -> None:
    music, samples = folder(tmp_path, "music"), folder(tmp_path, "samples")

    engine.apply(engine.plan_folders(add=[music, samples]), assume_yes)

    assert store.main_library_folder() == n(music)


def test_main_folder_chosen(engine: Engine, store: Store, tmp_path: Path) -> None:
    music, big = folder(tmp_path, "music"), folder(tmp_path, "big", "music")
    engine.apply(engine.plan_folders(add=[music, big]), assume_yes)

    plan = engine.plan_folders(main=big)
    engine.apply(plan, assume_yes)

    assert plan.folders == (FolderChange("main", n(big)),)
    assert "becomes the main folder" in render_text(plan)
    assert store.main_library_folder() == n(big)


def test_main_folder_added_in_the_same_plan(engine: Engine, store: Store, tmp_path: Path) -> None:
    music, big = folder(tmp_path, "music"), folder(tmp_path, "big")
    engine.apply(engine.plan_folders(add=[music]), assume_yes)

    engine.apply(engine.plan_folders(add=[big], main=big), assume_yes)

    assert store.main_library_folder() == n(big)


def test_main_folder_not_listed(engine: Engine, tmp_path: Path) -> None:
    engine.apply(engine.plan_folders(add=[folder(tmp_path, "music")]), assume_yes)

    with pytest.raises(InvalidArgumentError, match="not a library folder"):
        engine.plan_folders(main=folder(tmp_path, "other"))


def test_main_folder_removed(engine: Engine, store: Store, tmp_path: Path) -> None:
    music, samples = folder(tmp_path, "music"), folder(tmp_path, "samples")
    engine.apply(engine.plan_folders(add=[music, samples]), assume_yes)

    plan = engine.plan_folders(remove=[music])
    engine.apply(plan, assume_yes)

    assert FolderChange("main", n(samples)) in plan.folders
    assert store.main_library_folder() == n(samples)


def test_parent_takes_over_main(engine: Engine, store: Store, tmp_path: Path) -> None:
    other, house = folder(tmp_path, "other"), folder(tmp_path, "music", "house")
    engine.apply(engine.plan_folders(add=[house, other]), assume_yes)

    engine.apply(engine.plan_folders(add=[tmp_path / "music"]), assume_yes)

    assert store.main_library_folder() == n(tmp_path / "music")
