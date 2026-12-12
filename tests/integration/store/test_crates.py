import dataclasses
from pathlib import Path

import pytest

from support.store import old_database
from tunedex.model.ids import NodeId
from tunedex.model.playlist import Crate, Folder, Playlist
from tunedex.model.track import Track
from tunedex.store import Store
from tunedex.store.database import transaction
from tunedex.store.migrations import bundled_migrations
from tunedex.store.operations import MergeTracks

MIXXX = "mixxx-1a2b3c4d5e6f"


def test_crate_round_trip(store: Store) -> None:
    a, b = Track(path_origin="/music/a.mp3"), Track(path_origin="/music/b.mp3")
    store.add_track(a)
    store.add_track(b)
    crate = Crate(name="Techno", tracks=(a.id, b.id))
    folder = Folder(name="Bins", children=(crate,))

    store.add_node(folder)

    assert store.get_node(crate.id) == crate
    assert store.load_library().playlists == (folder,)


def test_merge_inside_a_crate(store: Store) -> None:
    a, b = Track(path_origin="/music/a.mp3"), Track(path_origin="/music/b.mp3")
    store.add_track(a)
    store.add_track(b)
    crate = Crate(name="Techno", tracks=(a.id, b.id))
    store.add_node(crate)

    store.apply_operations([MergeTracks(a, (b.id,))], expected_revision=store.revision())

    assert store.get_node(crate.id) == dataclasses.replace(crate, tracks=(a.id,))


@pytest.fixture
def version_ten(tmp_path: Path) -> tuple[Path, list[Track], dict[str, NodeId]]:
    """A schema 10 library with a Mixxx copy: Mixxx/Crates/{Techno, House}, and Sets/Friday."""
    path = tmp_path / "library.db"
    tracks = [Track(path_origin=f"/music/{name}.mp3") for name in "ab"]
    old_database(path, 10, tracks)
    techno = Playlist(name="Techno", entries=(tracks[0].id, tracks[1].id, tracks[0].id))
    house = Playlist(name="House", entries=(tracks[1].id, tracks[1].id))
    crates = Folder(name="Crates", children=(techno, house))
    friday = Playlist(name="Friday", entries=(tracks[0].id, tracks[0].id))
    tree = [Folder(name="Mixxx", children=(crates,)), Folder(name="Sets", children=(friday,))]
    with Store.open(path, migrations=bundled_migrations()[:10]) as store:
        db = store._db  # pyright: ignore[reportPrivateUsage]
        with transaction(db):
            store._insert_nodes([(None, i, n) for i, n in enumerate(tree)])  # pyright: ignore[reportPrivateUsage]
            db.execute(
                "INSERT INTO sources (name, root_node_id, imported_at) VALUES (?, ?, ?)",
                (MIXXX, str(tree[0].id), "2026-12-01T00:00:00+00:00"),
            )
            db.executemany(
                "INSERT INTO node_links (source, item_key, node_id) VALUES (?, ?, ?)",
                [(MIXXX, "folder:Crates", str(crates.id)), (MIXXX, "crate:7", str(techno.id))],
            )
    return path, tracks, {"techno": techno.id, "house": house.id, "friday": friday.id}


def test_copy_of_a_crate_migrated(
    version_ten: tuple[Path, list[Track], dict[str, NodeId]],
) -> None:
    path, (a, b), ids = version_ten

    with Store.open(path) as store:
        techno = store.get_node(ids["techno"])
        house = store.get_node(ids["house"])
        assert techno == Crate(name="Techno", tracks=(a.id, b.id), id=ids["techno"])
        assert house == Crate(name="House", tracks=(b.id,), id=ids["house"])
        assert store.node_links(MIXXX)["crate:7"] == ids["techno"]


def test_own_playlist_elsewhere_unchanged(
    version_ten: tuple[Path, list[Track], dict[str, NodeId]],
) -> None:
    path, (a, _b), ids = version_ten

    with Store.open(path) as store:
        assert store.get_node(ids["friday"]) == Playlist(
            name="Friday", entries=(a.id, a.id), id=ids["friday"]
        )
