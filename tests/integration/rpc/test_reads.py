from pathlib import Path

from support.audio import CLIPS, picture_copy
from support.images import png
from support.rpc import Client, ThreadServer
from tunedex.model.library import Library
from tunedex.model.playlist import Folder, Playlist
from tunedex.model.track import Track
from tunedex.store import Store


def make_library(
    home: Path, tracks: list[Track], nodes: tuple[Folder | Playlist, ...] = ()
) -> None:
    home.mkdir(parents=True, exist_ok=True)
    with Store.open(home / "library.db") as store:
        store.replace_library(Library.build(tracks, nodes))


def numbered(tmp_path: Path, count: int) -> list[Track]:
    return [
        Track(path_origin=str(tmp_path / f"{n:03}.mp3"), title=f"{n:03}", bpm=100.0 + n % 60)
        for n in range(count)
    ]


def test_a_page_of_tracks(home: Path, tmp_path: Path) -> None:
    make_library(home, numbered(tmp_path, 300))
    server = ThreadServer(home)
    try:
        server.client.hello()
        page = server.client.call("library.tracks", {"offset": 100, "limit": 50})
    finally:
        server.close()

    assert [t["title"] for t in page["tracks"]] == [f"{n:03}" for n in range(100, 150)]
    assert (page["total"], page["offset"], page["format"]) == (300, 100, "tunedex-tracks")


def test_default_limit_is_500(home: Path, tmp_path: Path) -> None:
    make_library(home, numbered(tmp_path, 600))
    server = ThreadServer(home)
    try:
        server.client.hello()
        page = server.client.call("library.tracks")
    finally:
        server.close()

    assert (len(page["tracks"]), page["total"]) == (500, 600)


def test_filtered_and_sorted_tracks(home: Path, tmp_path: Path) -> None:
    make_library(home, numbered(tmp_path, 60))
    server = ThreadServer(home)
    try:
        server.client.hello()
        page = server.client.call(
            "library.tracks",
            {"where": ["bpm>=155"], "sort": {"field": "bpm", "descending": True}},
        )
    finally:
        server.close()

    assert [t["bpm"] for t in page["tracks"]] == [159.0, 158.0, 157.0, 156.0, 155.0]
    assert page["total"] == 5


def test_tracks_of_a_playlist(home: Path, tmp_path: Path) -> None:
    tracks = numbered(tmp_path, 3)
    make_library(
        home,
        tracks,
        (Folder(name="Sets", children=(Playlist(name="Friday", entries=(tracks[1].id,)),)),),
    )
    server = ThreadServer(home)
    try:
        server.client.hello()
        page = server.client.call("library.tracks", {"playlists": ["Sets/Friday"]})
        tree = server.client.call("library.playlists")
        unknown = server.client.error("library.tracks", {"playlists": ["Sets/Fryday"]})
    finally:
        server.close()

    assert [t["title"] for t in page["tracks"]] == ["001"]
    assert [(n["name"], n["kind"], n["tracks"]) for n in tree["nodes"]] == [
        ("Sets", "folder", None),
        ("Friday", "playlist", 1),
    ]
    assert unknown["data"]["code"] == "unknown_playlist"


def test_one_track_and_an_unknown_one(home: Path, tmp_path: Path) -> None:
    tracks = numbered(tmp_path, 2)
    make_library(home, tracks)
    server = ThreadServer(home)
    try:
        server.client.hello()
        by_id = server.client.call("library.track", {"track": str(tracks[0].id)})
        by_path = server.client.call("library.track", {"track": tracks[1].path})
        error = server.client.error("library.track", {"track": "/nowhere/x.mp3"})
    finally:
        server.close()

    assert by_id["track"]["title"] == "000"
    assert (by_path["format"], by_path["present"]) == ("tunedex-track", False)
    assert error["data"]["code"] == "not_found"
    assert "/nowhere/x.mp3" in error["message"]


def test_a_home_without_a_library_reads_as_empty(client: Client, home: Path) -> None:
    assert client.call("library.status")["library_exists"] is False
    assert client.call("library.revision") == {"revision": 0}
    assert client.call("library.playlists")["nodes"] == []
    assert client.call("library.tracks") == {
        "format": "tunedex-tracks",
        "version": 1,
        "tracks": [],
        "total": 0,
        "duration_us": 0,
        "offset": 0,
    }
    assert client.error("library.track", {"track": "x"})["data"]["code"] == "not_found"
    assert not home.exists()


def test_artwork(home: Path, tmp_path: Path) -> None:
    image = png(40, 30)
    covered = picture_copy(tmp_path / "music", "mp3", [(3, image)], name="covered.mp3")
    plain = tmp_path / "music" / "plain.flac"
    plain.write_bytes((CLIPS / "silence.flac").read_bytes())
    tracks = [
        Track(path_origin=str(covered), title="covered"),
        Track(path_origin=str(plain), title="plain"),
        Track(path_origin=str(tmp_path / "gone.mp3"), title="gone"),
    ]
    make_library(home, tracks)
    server = ThreadServer(home)
    try:
        server.client.hello()
        revision = server.client.call("library.revision")
        found = server.client.call("track.artwork", {"track": str(covered)})
        none = server.client.call("track.artwork", {"track": str(plain)})
        gone = server.client.call("track.artwork", {"track": str(tracks[2].id)})
        after = server.client.call("library.revision")
    finally:
        server.close()

    path = Path(found["path"])
    assert path.parent == home / "cache" / "artwork"
    assert path.read_bytes() == image
    assert (found["media_type"], found["width"], found["height"]) == ("image/png", 40, 30)
    empty = {"path": None, "media_type": None, "width": None, "height": None}
    assert none == empty
    assert gone == empty
    assert after == revision


def test_a_library_being_created_reads_as_empty_until_it_is_ready(
    home: Path, tmp_path: Path
) -> None:
    from tunedex.home import Home
    from tunedex.rpc.methods import Reader

    home.mkdir(parents=True)
    reader = Reader(Home(home))
    try:
        (home / "library.db").write_bytes(b"")  # the first apply has just created it
        assert reader.store().list_tracks() == []

        (home / "library.db").unlink()
        make_library(home, numbered(tmp_path, 3))
        assert len(reader.store().list_tracks()) == 3
    finally:
        reader.close()


def test_tracks_say_their_timeline(home: Path, tmp_path: Path) -> None:
    make_library(
        home,
        [
            Track(path_origin=str(tmp_path / "a.mp3"), title="a"),
            Track(path_origin=str(tmp_path / "b.mp3"), title="b", timeline="mixxx"),
        ],
    )
    server = ThreadServer(home)
    try:
        server.client.hello()
        page = server.client.call("library.tracks", {})
    finally:
        server.close()

    assert [t["timeline"] for t in page["tracks"]] == ["file", "mixxx"]


def test_search_gives_the_total_length(home: Path, tmp_path: Path) -> None:
    minute = 60_000_000
    make_library(
        home,
        [
            Track(path_origin=str(tmp_path / "1.mp3"), artist="Rødhåd", duration_us=5 * minute),
            Track(path_origin=str(tmp_path / "2.mp3"), artist="Rødhåd", duration_us=6 * minute),
            Track(path_origin=str(tmp_path / "3.mp3"), artist="Other", duration_us=7 * minute),
        ],
    )
    server = ThreadServer(home)
    try:
        server.client.hello()
        page = server.client.call("library.tracks", {"search": "rodhad", "limit": 1})
    finally:
        server.close()

    assert (len(page["tracks"]), page["total"], page["duration_us"]) == (1, 2, 11 * minute)
    assert page["tracks"][0]["present"] is False


def test_playlist_in_its_order_and_bad_new_parameters(home: Path, tmp_path: Path) -> None:
    tracks = numbered(tmp_path, 3)
    friday = Playlist(name="Friday", entries=(tracks[2].id, tracks[0].id, tracks[1].id))
    make_library(home, tracks, (Folder(name="Sets", children=(friday,)),))
    server = ThreadServer(home)
    try:
        server.client.hello()
        page = server.client.call(
            "library.tracks", {"playlists": ["Sets/Friday"], "sort": {"field": "position"}}
        )
        no_playlist = server.client.error("library.tracks", {"sort": {"field": "position"}})
        unknown_source = server.client.error("library.tracks", {"sources": ["serato"]})
        any_of = server.client.call("library.tracks", {"any": ["title=001", "title=002"]})
    finally:
        server.close()

    assert [t["title"] for t in page["tracks"]] == ["002", "000", "001"]
    assert no_playlist["data"]["code"] == "invalid_rule"
    assert "position" in no_playlist["message"]
    assert unknown_source["data"]["code"] == "invalid_rule"
    assert "serato" in unknown_source["message"]
    assert any_of["total"] == 2
