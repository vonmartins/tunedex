"""Replacing the whole playlist tree in one operation (specs/playlist-editing)."""

import dataclasses
import datetime

import pytest

from tunedex.model.errors import ValidationError
from tunedex.model.playlist import Folder, Playlist
from tunedex.model.track import Track
from tunedex.store import Store
from tunedex.store.operations import CopyNodes, RegisterSource, ReplacePlaylists

SOURCE = "mixxx-1a2b3c4d5e6f"
WHEN = datetime.datetime(2026, 12, 10, tzinfo=datetime.UTC)


@pytest.fixture
def tree(store: Store) -> tuple[Store, Folder, Playlist]:
    track = Track(path_origin="/music/a.mp3")
    store.add_track(track)
    peak = Playlist(name="Peak", entries=(track.id,))
    folder = Folder(name="Mixxx")
    store.apply_operations(
        [
            RegisterSource(SOURCE, WHEN),
            CopyNodes(SOURCE, ((folder.id, peak),), {"playlist:4": peak.id}, folder),
        ]
    )
    store.record_sync("m3u-aaaaaaaaaaaa", {peak.id: "f" * 64}, WHEN)
    return store, folder, peak


def test_moved_and_renamed_node_keeps_its_state(tree: tuple[Store, Folder, Playlist]) -> None:
    store, folder, peak = tree
    revision = store.revision()
    moved = dataclasses.replace(peak, name="Peak time")

    store.apply_operations(
        [ReplacePlaylists((moved, Folder(id=folder.id, name="Mixxx")))],
        expected_revision=revision,
    )

    assert [n.name for n in store.children()] == ["Peak time", "Mixxx"]
    assert store.get_node(peak.id) == moved
    assert store.node_links(SOURCE) == {"playlist:4": peak.id}
    assert store.sync_state("m3u-aaaaaaaaaaaa") == {peak.id: "f" * 64}
    info = store.source(SOURCE)
    assert info is not None and info.root_node_id == folder.id
    assert store.revision() > revision


def test_deleted_nodes_lose_their_state(tree: tuple[Store, Folder, Playlist]) -> None:
    store, _, _ = tree

    store.apply_operations([ReplacePlaylists(())])

    assert store.children() == ()
    assert store.node_links(SOURCE) == {"playlist:4": None}
    assert store.sync_state("m3u-aaaaaaaaaaaa") == {}
    info = store.source(SOURCE)
    assert info is not None and info.root_node_id is None


def test_unknown_entry_changes_nothing(tree: tuple[Store, Folder, Playlist]) -> None:
    store, folder, _ = tree
    before = store.children()
    ghost = Track(path_origin="/music/ghost.mp3")

    with pytest.raises(ValidationError):
        store.apply_operations([ReplacePlaylists((Playlist(name="X", entries=(ghost.id,)),))])

    assert store.children() == before
    assert store.get_node(folder.id).name == "Mixxx"
