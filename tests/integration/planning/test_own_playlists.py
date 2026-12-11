"""Imported playlists become tunedex's own copies (specs/library-import, library-store)."""

import dataclasses
import sqlite3
from pathlib import Path

import pytest

from support.mixxx import MixxxDatabase
from tunedex.adapters.mixxx import MixxxAdapter
from tunedex.model.playlist import Folder, Node, Playlist
from tunedex.planning import Engine, assume_yes, render_text
from tunedex.snapshots import SnapshotStore
from tunedex.store import Store

MIXXX = MixxxAdapter()


@pytest.fixture
def mixxx(tmp_path: Path) -> MixxxDatabase:
    return MixxxDatabase(tmp_path / "profile" / "mixxxdb.sqlite")


def import_now(engine: Engine, database: MixxxDatabase) -> None:
    database.db.commit()
    result = engine.apply(engine.plan_import(MIXXX, database.path), assume_yes)
    assert result.status in {"applied", "nothing"}


def node_at(store: Store, *path: str) -> Node:
    nodes = store.children()
    node: Node | None = None
    for name in path:
        (node,) = [n for n in nodes if n.name == name]
        nodes = list(node.children) if isinstance(node, Folder) else []
    assert node is not None
    return node


def names(store: Store, *path: str) -> list[str]:
    folder = node_at(store, *path)
    assert isinstance(folder, Folder)
    return [c.name for c in folder.children]


def test_first_import_copies(engine: Engine, store: Store, mixxx: MixxxDatabase) -> None:
    a = mixxx.add_track("/music/a.mp3")
    mixxx.add_playlist("Warmup", [a])
    mixxx.add_playlist("Peak", [a])
    mixxx.add_crate("Techno", [a])

    plan = engine.plan_import(MIXXX, mixxx.path)

    assert [(n.change, "/".join(n.path)) for n in plan.nodes] == [
        ("added", "Mixxx"),
        ("added", "Mixxx/Playlists"),
        ("added", "Mixxx/Playlists/Warmup"),
        ("added", "Mixxx/Playlists/Peak"),
        ("added", "Mixxx/Crates"),
        ("added", "Mixxx/Crates/Techno"),
    ]
    assert plan.nodes[2].entries_added == ("/music/a.mp3",)
    assert "  + Mixxx/Playlists/Peak (playlist" in render_text(plan)
    engine.apply(plan, assume_yes)
    assert names(store, "Mixxx", "Playlists") == ["Warmup", "Peak"]
    assert names(store, "Mixxx", "Crates") == ["Techno"]


def test_edited_copy_left_alone(engine: Engine, store: Store, mixxx: MixxxDatabase) -> None:
    mixxx.add_playlist("Peak", [mixxx.add_track("/music/a.mp3")])
    import_now(engine, mixxx)
    peak = node_at(store, "Mixxx", "Playlists", "Peak")
    store.update_node(dataclasses.replace(peak, name="Peak time"))
    store.move_node(peak.id, None)

    plan = engine.plan_import(MIXXX, mixxx.path)

    assert plan.nodes == ()
    assert [n.name for n in store.children()] == ["Mixxx", "Peak time"]
    assert names(store, "Mixxx", "Playlists") == []


def test_new_playlist_in_the_app(engine: Engine, store: Store, mixxx: MixxxDatabase) -> None:
    a = mixxx.add_track("/music/a.mp3")
    mixxx.add_playlist("Peak", [a])
    import_now(engine, mixxx)
    before = node_at(store, "Mixxx", "Playlists", "Peak")
    mixxx.add_playlist("Closing", [a])

    plan = engine.plan_import(MIXXX, mixxx.path)
    engine.apply(plan, assume_yes)

    assert [(n.change, "/".join(n.path)) for n in plan.nodes] == [
        ("added", "Mixxx/Playlists/Closing")
    ]
    assert names(store, "Mixxx", "Playlists") == ["Peak", "Closing"]
    assert node_at(store, "Mixxx", "Playlists", "Peak") == before


def test_parent_copy_deleted(engine: Engine, store: Store, mixxx: MixxxDatabase) -> None:
    a = mixxx.add_track("/music/a.mp3")
    mixxx.add_crate("Techno", [a])
    import_now(engine, mixxx)
    store.delete_node(node_at(store, "Mixxx", "Crates").id)
    mixxx.add_crate("House", [a])

    import_now(engine, mixxx)

    assert names(store, "Mixxx") == ["Playlists", "House"]


def test_source_folder_made_again(engine: Engine, store: Store, mixxx: MixxxDatabase) -> None:
    a = mixxx.add_track("/music/a.mp3")
    mixxx.add_playlist("Peak", [a])
    import_now(engine, mixxx)
    store.delete_node(node_at(store, "Mixxx").id)
    mixxx.add_playlist("Closing", [a])

    import_now(engine, mixxx)

    assert [n.name for n in store.children()] == ["Mixxx"]
    assert names(store, "Mixxx") == ["Closing"]


def test_snapshot_restore_brings_back_nodes_and_links(
    engine: Engine, store: Store, snapshots: SnapshotStore, mixxx: MixxxDatabase
) -> None:
    a = mixxx.add_track("/music/a.mp3")
    mixxx.add_playlist("Peak", [a])
    import_now(engine, mixxx)
    source = store.sources()[0].name
    links = store.node_links(source)
    mixxx.add_playlist("Closing", [a])
    result = engine.apply(engine.plan_import(MIXXX, mixxx.path), assume_yes)
    assert result.snapshot is not None

    path = store.path
    assert path is not None
    store.close()
    snapshots.restore(snapshots.get("library", result.snapshot))
    with Store.open(path) as restored:
        assert restored.node_links(source) == links


# Exports


def test_export_then_import_copies_nothing(
    engine: Engine, store: Store, mixxx: MixxxDatabase
) -> None:
    mixxx.add_track("/music/a.mp3")
    import_now(engine, mixxx)
    (track,) = store.list_tracks()
    store.add_node(Folder(name="Techno", children=(Playlist(name="Peak", entries=(track.id,)),)))
    mixxx.close()
    engine.apply(engine.plan_export(MIXXX, mixxx.path), assume_yes)
    store.delete_node(node_at(store, "Techno").id)

    plan = engine.plan_import(MIXXX, mixxx.path)

    assert plan.nodes == ()


def test_copy_renamed_and_moved_goes_back(
    engine: Engine, store: Store, mixxx: MixxxDatabase
) -> None:
    crate = mixxx.add_crate("Techno", [mixxx.add_track("/music/a.mp3")])
    import_now(engine, mixxx)
    techno = node_at(store, "Mixxx", "Crates", "Techno")
    store.update_node(dataclasses.replace(techno, name="Techno peak"))
    store.move_node(techno.id, None)
    mixxx.close()

    engine.apply(engine.plan_export(MIXXX, mixxx.path), assume_yes)

    with sqlite3.connect(mixxx.path) as db:
        crates = db.execute("SELECT id, name FROM crates").fetchall()
        playlists = db.execute("SELECT count(*) FROM Playlists WHERE hidden = 0").fetchone()
    assert (crates, playlists) == ([(crate, "Techno peak")], (0,))


# Libraries from earlier versions


def test_folder_of_an_earlier_version_adopted(
    engine: Engine, store: Store, mixxx: MixxxDatabase
) -> None:
    a, b = mixxx.add_track("/music/a.mp3"), mixxx.add_track("/music/b.mp3")
    peak = mixxx.add_playlist("Peak", [a])
    import_now(engine, mixxx)
    source = store.sources()[0].name
    with sqlite3.connect(store.path) as db:  # type: ignore[arg-type]
        db.execute("DELETE FROM node_links")  # as an earlier version left it
    before = node_at(store, "Mixxx", "Playlists", "Peak")
    mixxx.db.execute(
        "INSERT INTO PlaylistTracks (playlist_id, track_id, position) VALUES (?, ?, 2)", (peak, b)
    )

    import_now(engine, mixxx)

    assert node_at(store, "Mixxx", "Playlists", "Peak") == before
    assert names(store, "Mixxx", "Playlists") == ["Peak"]
    assert store.node_links(source)[f"playlist:{peak}"] == before.id


def test_export_adopts_a_folder_of_an_earlier_version(
    engine: Engine, store: Store, mixxx: MixxxDatabase
) -> None:
    crate = mixxx.add_crate("Techno", [mixxx.add_track("/music/a.mp3")])
    import_now(engine, mixxx)
    source = store.sources()[0].name
    with sqlite3.connect(store.path) as db:  # type: ignore[arg-type]
        db.execute("DELETE FROM node_links")  # as an earlier version left it
    techno = node_at(store, "Mixxx", "Crates", "Techno")
    store.update_node(dataclasses.replace(techno, name="Techno peak"))
    mixxx.close()

    engine.apply(engine.plan_export(MIXXX, mixxx.path), assume_yes)

    with sqlite3.connect(mixxx.path) as db:
        assert db.execute("SELECT id, name FROM crates").fetchall() == [(crate, "Techno peak")]
    links = store.node_links(source)
    assert links[f"crate:{crate}"] == techno.id
    assert links["folder:Crates"] == node_at(store, "Mixxx", "Crates").id
