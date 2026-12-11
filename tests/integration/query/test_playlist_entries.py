"""Playlists by id, rows by entry and entry counts (specs/library-query)."""

import pytest

from tunedex import query
from tunedex.model.playlist import Playlist
from tunedex.model.track import Track
from tunedex.query import Sort, parse_where
from tunedex.store import Store


@pytest.fixture
def repeated(store: Store) -> tuple[Track, Track, Playlist]:
    a = Track(path_origin="/music/a.mp3", title="A", duration_us=5_000_000)
    b = Track(path_origin="/music/b.mp3", title="B", bpm=140.0, duration_us=6_000_000)
    store.add_track(a)
    store.add_track(b)
    playlist = Playlist(name="AC/DC", entries=(a.id, b.id, a.id))
    store.add_node(playlist)
    return a, b, playlist


def rows(store: Store, playlist: Playlist, **more: object) -> list[tuple[str | None, int | None]]:
    found = query.select_rows(store, playlists=[str(playlist.id)], **more)  # type: ignore[arg-type]
    return [(t.title, p) for t, p in found]


def test_playlist_with_a_slash_by_id(store: Store, repeated: tuple[Track, Track, Playlist]) -> None:
    a, b, playlist = repeated

    found = query.select(store, playlists=[str(playlist.id)])

    assert {t.id for t in found} == {a.id, b.id}


def test_rows_by_entry(store: Store, repeated: tuple[Track, Track, Playlist]) -> None:
    *_, playlist = repeated

    assert rows(store, playlist, sort=Sort("position")) == [("A", 0), ("B", 1), ("A", 2)]
    assert rows(store, playlist, sort=Sort("position", descending=True)) == [
        ("A", 2),
        ("B", 1),
        ("A", 0),
    ]
    assert rows(store, playlist, sort=Sort("title")) == [("A", None), ("B", None)]


def test_filtered_entries_keep_their_positions(
    store: Store, repeated: tuple[Track, Track, Playlist]
) -> None:
    *_, playlist = repeated

    found = rows(store, playlist, sort=Sort("position"), where=[parse_where("bpm!=")])

    assert found == [("B", 1)]


def test_page_counts_entries(store: Store, repeated: tuple[Track, Track, Playlist]) -> None:
    *_, playlist = repeated

    page = query.select_page(
        store, playlists=[str(playlist.id)], sort=Sort("position"), offset=1, limit=1
    )

    assert (page.total, page.duration_us, page.positions) == (3, 16_000_000, (1,))
    assert [t.title for t in page.tracks] == ["B"]


def test_tree_counts_entries(store: Store, repeated: tuple[Track, Track, Playlist]) -> None:
    *_, playlist = repeated

    (node,) = query.playlist_tree(store)
    view = query.playlist_view(store, str(playlist.id))

    assert (node.tracks, node.entries) == (2, 3)
    assert (view.tracks, view.entries) == (2, 3)
