"""Planning and applying playlist edits (specs/playlist-editing)."""

import sqlite3
from pathlib import Path

import pytest

from support.mixxx import MixxxDatabase
from tunedex.adapters.mixxx import MixxxAdapter
from tunedex.model.playlist import Folder, Node, Playlist
from tunedex.model.track import Track
from tunedex.planning import Engine, assume_yes, render_text
from tunedex.planning.playlists import Add, Create, Move, Rename
from tunedex.snapshots import SnapshotStore
from tunedex.store import Store

MIXXX = MixxxAdapter()


@pytest.fixture
def tracks(store: Store) -> tuple[Track, Track]:
    a, b = Track(path_origin="/music/a.mp3"), Track(path_origin="/music/b.mp3")
    store.add_track(a)
    store.add_track(b)
    store.add_node(Folder(name="Sets", children=(Playlist(name="Friday"),)))
    return a, b


def top(store: Store, name: str) -> Node:
    (node,) = [n for n in store.children() if n.name == name]
    return node


def test_plan_listed_then_applied_once(
    engine: Engine, store: Store, snapshots: SnapshotStore, tracks: tuple[Track, Track]
) -> None:
    a, b = tracks
    path = store.path
    assert path is not None
    revision = store.revision()

    plan = engine.plan_playlists(
        [
            Create(kind="playlist", name="Sunday", parent="Sets"),
            Add(playlist="Sets/Sunday", tracks=(a.id,)),
            Add(playlist="Sets/Sunday", tracks=(b.id,)),
            Rename(node="Sets/Friday", name="Friday night"),
        ]
    )

    assert store.revision() == revision
    text = render_text(plan)
    assert "+ Sets/Sunday" in text and "Sets/Friday night" in text
    result = engine.apply(plan, assume_yes)
    assert result.status == "applied" and result.snapshot is not None
    sets = top(store, "Sets")
    assert isinstance(sets, Folder)
    assert [c.name for c in sets.children] == ["Friday night", "Sunday"]
    sunday = sets.children[1]
    assert isinstance(sunday, Playlist) and sunday.entries == (a.id, b.id)

    store.close()
    snapshots.restore(snapshots.get("library", result.snapshot))
    with Store.open(path) as restored:
        (folder,) = restored.children()
        assert isinstance(folder, Folder)
        assert [c.name for c in folder.children] == ["Friday"]


def test_stale_plan_refused(engine: Engine, store: Store, tracks: tuple[Track, Track]) -> None:
    plan = engine.plan_playlists([Rename(node="Sets", name="Old sets")])
    store.add_node(Playlist(name="Late"))

    with pytest.raises(Exception, match="changed since the plan"):
        engine.apply(plan, assume_yes)


def test_no_change_is_an_empty_plan(engine: Engine, tracks: tuple[Track, Track]) -> None:
    assert engine.plan_playlists([Rename(node="Sets", name="Sets")]).empty


def test_copy_moved_out_of_mixxx_still_exported(
    engine: Engine, store: Store, tmp_path: Path
) -> None:
    mixxx = MixxxDatabase(tmp_path / "profile" / "mixxxdb.sqlite")
    crate = mixxx.add_crate("Techno", [mixxx.add_track("/music/a.mp3")])
    mixxx.db.commit()
    engine.apply(engine.plan_import(MIXXX, mixxx.path), assume_yes)
    engine.apply(
        engine.plan_playlists(
            [
                Move(node="Mixxx/Crates/Techno", parent=None, position=0),
                Rename(node="Techno", name="Techno peak"),
            ]
        ),
        assume_yes,
    )
    mixxx.close()

    engine.apply(engine.plan_export(MIXXX, mixxx.path), assume_yes)

    with sqlite3.connect(mixxx.path) as db:
        assert db.execute("SELECT id, name FROM crates").fetchall() == [(crate, "Techno peak")]


def test_move_among_siblings_is_a_change(engine: Engine, store: Store) -> None:
    store.add_node(Folder(name="Sets", children=(
        Playlist(name="A"), Playlist(name="B"), Playlist(name="C"),
    )))  # fmt: skip

    plan = engine.plan_playlists([Move(node="Sets/C", parent="Sets", position=0)])

    assert [(n.path, n.moved) for n in plan.nodes] == [(("Sets", "C"), True)]
    assert "moved among its neighbours" in render_text(plan)
    engine.apply(plan, assume_yes)
    sets = top(store, "Sets")
    assert isinstance(sets, Folder)
    assert [c.name for c in sets.children] == ["C", "A", "B"]
