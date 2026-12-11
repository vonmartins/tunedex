"""Playlists linked to the source items they come from or go to (specs/library-store)."""

import dataclasses
import datetime
import sqlite3
from pathlib import Path

import pytest

from support.store import old_database
from tunedex.model.playlist import Folder, Playlist
from tunedex.model.track import Track
from tunedex.store import Store
from tunedex.store.errors import NotFoundError
from tunedex.store.operations import CopyNodes, LinkNodes, RegisterSource

SOURCE = "mixxx-1a2b3c4d5e6f"
WHEN = datetime.datetime(2026, 12, 10, tzinfo=datetime.UTC)


@pytest.fixture
def linked(store: Store) -> tuple[Store, Folder, Playlist]:
    track = Track(path_origin="/music/a.mp3")
    store.add_track(track)
    peak = Playlist(name="Peak", entries=(track.id,))
    playlists = Folder(name="Playlists", children=(peak,))
    folder = Folder(name="Mixxx")
    store.apply_operations(
        [
            RegisterSource(SOURCE, WHEN),
            CopyNodes(
                SOURCE,
                ((folder.id, playlists),),
                {"folder:Playlists": playlists.id, "playlist:4": peak.id},
                folder,
            ),
        ]
    )
    return store, folder, peak


def test_copy_and_links(linked: tuple[Store, Folder, Playlist]) -> None:
    store, folder, peak = linked

    (root,) = store.children()
    assert isinstance(root, Folder) and root.id == folder.id
    (playlists,) = root.children
    assert isinstance(playlists, Folder) and playlists.children == (peak,)
    assert store.source(SOURCE).root_node_id == folder.id  # type: ignore[union-attr]
    assert store.node_links(SOURCE) == {"folder:Playlists": playlists.id, "playlist:4": peak.id}


def test_copy_under_an_existing_folder(linked: tuple[Store, Folder, Playlist]) -> None:
    store, folder, _peak = linked
    closing = Playlist(name="Closing")

    store.apply_operations([CopyNodes(SOURCE, ((folder.id, closing),), {"playlist:9": closing.id})])

    (root,) = store.children()
    assert isinstance(root, Folder) and root.children[-1] == closing
    assert store.node_links(SOURCE)["playlist:9"] == closing.id


def test_parent_gone_changes_nothing(linked: tuple[Store, Folder, Playlist]) -> None:
    store, folder, _peak = linked
    store.delete_node(folder.id)
    revision = store.revision()

    with pytest.raises(NotFoundError):
        store.apply_operations(
            [CopyNodes(SOURCE, ((folder.id, Playlist(name="Closing")),), {"playlist:9": folder.id})]
        )

    assert store.revision() == revision and "playlist:9" not in store.node_links(SOURCE)


def test_parent_not_a_folder(linked: tuple[Store, Folder, Playlist]) -> None:
    store, _folder, peak = linked
    with pytest.raises(Exception, match="not a folder"):
        store.apply_operations([CopyNodes(SOURCE, ((peak.id, Playlist(name="X")),), {})])


def test_deleted_node_leaves_a_dismissed_link(linked: tuple[Store, Folder, Playlist]) -> None:
    store, folder, _peak = linked

    store.delete_node(folder.id)

    assert store.node_links(SOURCE) == {"folder:Playlists": None, "playlist:4": None}


def test_relink_replaces_the_nodes_old_key(linked: tuple[Store, Folder, Playlist]) -> None:
    store, _folder, peak = linked

    store.apply_operations([LinkNodes(SOURCE, {"playlist:12": peak.id})])

    assert store.node_links(SOURCE)["playlist:12"] == peak.id
    assert "playlist:4" not in store.node_links(SOURCE)


def test_links_deleted_with_the_source(linked: tuple[Store, Folder, Playlist]) -> None:
    store, *_ = linked
    path = store.path
    assert path is not None
    store.close()
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("DELETE FROM sources WHERE name = ?", (SOURCE,))
        assert db.execute("SELECT count(*) FROM node_links").fetchone() == (0,)


def test_links_recorded_with_sync_state(store: Store) -> None:
    peak = Playlist(name="Peak")
    store.add_node(Folder(name="Techno", children=(peak,)))

    store.record_sync(
        "mixxx-abcdefabcdef", {peak.id: "0" * 64}, WHEN, links={"playlist:12": peak.id}
    )

    assert store.node_links("mixxx-abcdefabcdef") == {"playlist:12": peak.id}


def test_upgrade_from_version_nine(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    old_database(path, 9, [Track(path_origin="/music/a.mp3")])

    with Store.open(path) as store:
        assert store.node_links(SOURCE) == {}


def test_links_kept_when_a_node_is_replaced(linked: tuple[Store, Folder, Playlist]) -> None:
    store, folder, peak = linked
    (playlists,) = store.get_node(folder.id).children  # type: ignore[union-attr]

    store.update_node(dataclasses.replace(peak, name="Peak time"))
    store.update_node(store.get_node(folder.id))

    assert store.node_links(SOURCE) == {"folder:Playlists": playlists.id, "playlist:4": peak.id}


def test_move_keeps_id_and_link(linked: tuple[Store, Folder, Playlist]) -> None:
    store, folder, peak = linked

    store.move_node(peak.id, None, 0)

    assert [n.id for n in store.children()] == [peak.id, folder.id]
    assert store.node_links(SOURCE)["playlist:4"] == peak.id
    with pytest.raises(Exception, match="into itself"):
        store.move_node(folder.id, store.get_node(folder.id).children[0].id)  # type: ignore[union-attr]
