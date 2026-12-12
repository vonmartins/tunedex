"""Scanning several folders, and moves from outside the scanned one (specs/source-folder-scan,
specs/library-folders)."""

import datetime
import shutil
from pathlib import Path

import pytest

from support.audio import tagged_copy
from tunedex.model.paths import normalize_path
from tunedex.planning import Engine, InvalidArgumentError, assume_yes
from tunedex.snapshots import SnapshotStore
from tunedex.sources.folder_scan import scan_folder, scan_folders
from tunedex.sources.scan_plan import AddTrack, MarkMissing, MoveTrack
from tunedex.store import Store

NOW = datetime.datetime(2026, 12, 11, 12, 0, tzinfo=datetime.UTC)


def scanned(store: Store, *roots: Path) -> None:
    store.apply_scan(scan_folders(store, roots, clock=lambda: NOW).operations)


def paths(store: Store) -> list[str]:
    return sorted(t.path for t in store.list_tracks())


def test_all_folders_scanned(store: Store, tmp_path: Path) -> None:
    music, samples = tmp_path / "music", tmp_path / "samples"
    tagged_copy(music, "mp3", "a.mp3", title="A")
    tagged_copy(samples, "mp3", "kick.mp3", title="Kick")

    scanned(store, music, samples)

    assert paths(store) == [normalize_path(str(music / "a.mp3")),
                            normalize_path(str(samples / "kick.mp3"))]  # fmt: skip


def test_folder_not_found(store: Store, tmp_path: Path) -> None:
    music, usb = tmp_path / "music", tmp_path / "usb"
    tagged_copy(music, "mp3", "a.mp3", title="A")
    tagged_copy(usb, "mp3", "b.mp3", title="B")
    scanned(store, music, usb)
    shutil.rmtree(usb)

    plan = scan_folders(store, [music, usb], clock=lambda: NOW)

    assert not any(isinstance(op, MarkMissing) for op in plan.operations)
    assert f"{usb}: folder not found; its tracks are left as they are" in plan.warnings


def test_moved_in_from_another_folder(store: Store, tmp_path: Path) -> None:
    old = tagged_copy(tmp_path / "music" / "old", "mp3", "a.mp3", title="A")
    scanned(store, tmp_path / "music")
    (track,) = store.list_tracks()
    new = tmp_path / "music" / "new" / "a.mp3"
    new.parent.mkdir()
    old.rename(new)

    plan = scan_folder(store, new.parent, clock=lambda: NOW)

    assert [type(op) for op in plan.operations] == [MoveTrack]
    store.apply_scan(plan.operations)
    assert [(t.id, t.path) for t in store.list_tracks()] == [(track.id, normalize_path(str(new)))]


def test_copy_is_not_a_move(store: Store, tmp_path: Path) -> None:
    old = tagged_copy(tmp_path / "music" / "old", "mp3", "a.mp3", title="A")
    scanned(store, tmp_path / "music")
    copy = tmp_path / "music" / "new" / "a.mp3"
    copy.parent.mkdir()
    shutil.copyfile(old, copy)

    plan = scan_folder(store, copy.parent, clock=lambda: NOW)

    assert [type(op) for op in plan.operations] == [AddTrack]


def test_engine_scans_the_library_folders(engine: Engine, store: Store, tmp_path: Path) -> None:
    music = tmp_path / "music"
    tagged_copy(music, "mp3", "a.mp3", title="A")
    engine.apply(engine.plan_folders(add=[music]), assume_yes)

    plan = engine.plan_scan()
    engine.apply(plan, assume_yes)

    assert plan.title == "scan library folders"
    assert paths(store) == [normalize_path(str(music / "a.mp3"))]


def test_no_library_folders(engine: Engine) -> None:
    with pytest.raises(InvalidArgumentError, match="no library folders"):
        engine.plan_scan()


@pytest.fixture
def engine(store: Store, tmp_path: Path) -> Engine:
    return Engine(store, SnapshotStore(tmp_path / "snapshots"), clock=lambda: NOW)
