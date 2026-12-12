"""Crates in the tree, the node view and track listings (specs/library-query)."""

from pathlib import Path

import pytest

from tunedex import query
from tunedex.model.playlist import Crate, Folder
from tunedex.model.track import Track
from tunedex.query import Sort
from tunedex.rules.errors import RuleError
from tunedex.snapshots import SnapshotStore
from tunedex.store import Store


@pytest.fixture
def crate(store: Store) -> Crate:
    tracks = [Track(path_origin=f"/music/{n}.mp3", title=n.upper()) for n in "abc"]
    for track in tracks:
        store.add_track(track)
    crate = Crate(name="Techno", tracks=tuple(t.id for t in tracks))
    store.add_node(Folder(name="Bins", children=(crate,)))
    return crate


def test_crate_in_the_tree(store: Store, crate: Crate) -> None:
    (_bins, node) = query.playlist_tree(store)

    assert (node.id, node.kind, node.tracks, node.entries) == (str(crate.id), "crate", 3, None)
    view = query.playlist_view(store, str(crate.id))
    assert (view.kind, view.tracks, view.entries, view.rules) == ("crate", 3, None, None)


def test_crate_listed(store: Store, crate: Crate) -> None:
    rows = query.select_rows(store, playlists=[str(crate.id)], sort=Sort("title"))

    assert [(t.title, p) for t, p in rows] == [("A", None), ("B", None), ("C", None)]
    assert len(query.select(store, playlists=["Bins"])) == 3


def test_position_sort_refused(store: Store, crate: Crate) -> None:
    with pytest.raises(RuleError, match="crate has no positions"):
        query.select_rows(store, playlists=[str(crate.id)], sort=Sort("position"))


def test_crates_counted_in_status(store: Store, crate: Crate, tmp_path: Path) -> None:
    summary = query.status(store, SnapshotStore(tmp_path / "snapshots"))

    assert (summary.playlists, summary.crates, summary.folders) == (0, 1, 1)
