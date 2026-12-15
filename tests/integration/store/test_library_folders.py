import datetime

import pytest

from tunedex.model.track import Track
from tunedex.store import ConflictError, NotFoundError, Store
from tunedex.store.file_state import FileState
from tunedex.store.operations import (
    AddLibraryFolder,
    AddTrack,
    RemoveLibraryFolder,
    SetMainLibraryFolder,
)


def apply(store: Store, *operations: object) -> None:
    store.apply_operations(operations, expected_revision=store.revision())  # type: ignore[arg-type]


def test_added_in_order_and_removed(store: Store) -> None:
    apply(store, AddLibraryFolder("/music"), AddLibraryFolder("/samples/"))
    assert store.library_folders() == ["/music", "/samples"]

    apply(store, RemoveLibraryFolder("/music"), AddLibraryFolder("/music"))

    assert store.library_folders() == ["/samples", "/music"]


def test_twice_or_unknown_refused(store: Store) -> None:
    apply(store, AddLibraryFolder("/music"))
    revision = store.revision()

    with pytest.raises(ConflictError):
        apply(store, AddLibraryFolder("/music"))
    with pytest.raises(NotFoundError):
        apply(store, RemoveLibraryFolder("/samples"))

    assert store.library_folders() == ["/music"]
    assert store.revision() == revision


def test_file_states_by_size_and_hash(store: Store) -> None:
    now = datetime.datetime(2026, 12, 11, tzinfo=datetime.UTC)
    tracks = [Track(path_origin=f"/music/{n}.mp3") for n in "abc"]
    states = [
        FileState(track_id=t.id, size=size, mtime_ns=1, quick_hash=digest * 64, scanned_at=now)
        for t, size, digest in zip(tracks, (10, 10, 20), "aab", strict=True)
    ]
    apply(store, *(AddTrack(t, s) for t, s in zip(tracks, states, strict=True)))

    assert set(store.file_states_matching(10, "a" * 64)) == {tracks[0].id, tracks[1].id}
    assert store.file_states_matching(10, "b" * 64) == {}


def test_first_folder_is_main(store: Store) -> None:
    assert store.main_library_folder() is None

    apply(store, AddLibraryFolder("/music"), AddLibraryFolder("/samples"))

    assert store.main_library_folder() == "/music"


def test_main_folder_chosen(store: Store) -> None:
    apply(store, AddLibraryFolder("/music"), AddLibraryFolder("/mnt/big/music"))

    apply(store, SetMainLibraryFolder("/mnt/big/music/"))

    assert store.main_library_folder() == "/mnt/big/music"
    with pytest.raises(NotFoundError):
        apply(store, SetMainLibraryFolder("/elsewhere"))


def test_main_folder_removed(store: Store) -> None:
    apply(store, AddLibraryFolder("/music"), AddLibraryFolder("/samples"))

    apply(store, RemoveLibraryFolder("/music"))
    assert store.main_library_folder() == "/samples"
    apply(store, RemoveLibraryFolder("/samples"))
    assert store.main_library_folder() is None
