import datetime
import uuid
from pathlib import Path

import pytest

from tunedex.model.cue import Cue, CueKind
from tunedex.model.library import Library
from tunedex.model.playlist import Folder, MatchMode, Playlist, Rule, Smartlist
from tunedex.model.track import Track
from tunedex.planning import UnknownPlaylistError
from tunedex.query import (
    Sort,
    parse_where,
    playlist_tree,
    select,
    select_page,
    status,
    track_view,
)
from tunedex.rules import RuleError
from tunedex.snapshots import SnapshotStore
from tunedex.store import NotFoundError, Store
from tunedex.store.operations import RecordSourceValues, RegisterSource

NOW = datetime.datetime(2026, 10, 29, 12, 0, tzinfo=datetime.UTC)


@pytest.fixture
def tracks(tmp_path: Path) -> dict[str, Track]:
    def make(name: str, **fields: object) -> Track:
        path = tmp_path / "music" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"audio")
        return Track(path_origin=str(path), **fields)  # pyright: ignore[reportArgumentType]

    return {
        "a": make("techno/a.mp3", artist="beta", title="Rise", genre="Techno", bpm=132.0),
        "b": make("techno/b.mp3", artist="Alpha", title="Fall", genre="Techno", bpm=128.0),
        "c": make("house/c.mp3", artist="Alpha", title="Glow", genre="House", bpm=124.0),
    }


@pytest.fixture
def library(store: Store, tracks: dict[str, Track]) -> Store:
    a, b, c = tracks["a"], tracks["b"], tracks["c"]
    sets = Folder(
        name="Sets",
        children=(
            Playlist(name="Friday", entries=(a.id, b.id)),
            Playlist(name="Saturday", entries=(b.id, c.id)),
        ),
    )
    fast = Smartlist(
        name="Fast", match=MatchMode.ALL, rules=(Rule(field="bpm", operator="gte", values=(130,)),)
    )
    store.replace_library(Library.build(tracks.values(), (sets, fast)))
    return store


def titles(found: list[Track]) -> list[str | None]:
    return [t.title for t in found]


def test_ordered_by_artist_then_title(library: Store) -> None:
    assert titles(select(library)) == ["Fall", "Glow", "Rise"]


def test_combined_filters(library: Store, tmp_path: Path) -> None:
    found = select(
        library, where=[parse_where("genre=techno")], under=tmp_path / "music" / "techno"
    )
    assert titles(found) == ["Fall", "Rise"]
    assert titles(select(library, where=[parse_where("genre=techno"), parse_where("bpm>130")])) == [
        "Rise"
    ]


def test_playlist_folder_and_smartlist(library: Store) -> None:
    assert titles(select(library, playlists=["Sets"])) == ["Fall", "Glow", "Rise"]
    assert titles(select(library, playlists=["Sets/Friday"])) == ["Fall", "Rise"]
    assert titles(select(library, playlists=["Fast"])) == ["Rise"]


def test_unknown_playlist(library: Store) -> None:
    with pytest.raises(UnknownPlaylistError, match="Sets/Fryday"):
        select(library, playlists=["Sets/Fryday"])


def test_missing(library: Store, tracks: dict[str, Track]) -> None:
    Path(tracks["c"].path_origin).unlink()

    assert titles(select(library, missing=True)) == ["Glow"]


def test_track_view_by_path_and_id(library: Store, tracks: dict[str, Track]) -> None:
    cued = Track(
        path_origin=tracks["b"].path_origin,
        id=tracks["b"].id,
        title="Fall",
        cues=(Cue(kind=CueKind.HOT, start_us=0, slot=0), Cue(kind=CueKind.HOT, start_us=1, slot=1)),
    )
    library.update_track(cued)
    library.apply_operations(
        [RegisterSource("beets", NOW), RecordSourceValues(cued.id, "beets", {"title": "Fall"})]
    )

    view = track_view(library, cued.path_origin)

    assert view.track.title == "Fall"
    assert len(view.track.cues) == 2
    assert view.playlists == ("Sets/Friday", "Sets/Saturday")
    assert view.sources == ("beets",)
    assert view.present
    assert track_view(library, str(cued.id)).track.id == cued.id


def test_unknown_track(library: Store) -> None:
    with pytest.raises(NotFoundError, match=r"/music/none\.mp3"):
        track_view(library, "/music/none.mp3")
    with pytest.raises(NotFoundError):
        track_view(library, str(uuid.uuid4()))


def test_status(library: Store, tracks: dict[str, Track], tmp_path: Path) -> None:
    Path(tracks["a"].path_origin).unlink()
    snapshots = SnapshotStore(tmp_path / "snapshots")
    database = tmp_path / "library.db"
    snapshots.create("library", [database], reason="first")
    newest = snapshots.create("library", [database], reason="second")

    summary = status(library, snapshots)

    assert (summary.tracks, summary.missing) == (3, 1)
    assert (summary.playlists, summary.smartlists, summary.folders) == (2, 1, 1)
    assert [s.id for s in summary.snapshots] == [newest.id]
    assert summary.duplicate_groups == 0


def test_status_of_an_empty_library(tmp_path: Path) -> None:
    with Store.open(":memory:") as store:
        summary = status(store, SnapshotStore(tmp_path / "none"))

    assert (summary.tracks, summary.sources, summary.snapshots) == (0, (), ())
    assert not (tmp_path / "none").exists()


def test_playlist_tree(library: Store) -> None:
    tree = [(n.depth, n.name, n.kind, n.tracks) for n in playlist_tree(library)]

    assert tree == [
        (0, "Sets", "folder", None),
        (1, "Friday", "playlist", 2),
        (1, "Saturday", "playlist", 2),
        (0, "Fast", "smartlist", 1),
    ]


def test_sorted_by_bpm_descending_puts_tracks_without_bpm_last(
    store: Store, tmp_path: Path
) -> None:
    store.replace_library(
        Library.build(
            [
                Track(path_origin=str(tmp_path / "a.mp3"), title="none"),
                Track(path_origin=str(tmp_path / "b.mp3"), title="128", bpm=128.0),
                Track(path_origin=str(tmp_path / "c.mp3"), title="140", bpm=140.0),
            ],
            (),
        )
    )

    down = select(store, sort=Sort("bpm", descending=True))
    up = select(store, sort=Sort("bpm"))

    assert titles(down) == ["140", "128", "none"]
    assert titles(up) == ["128", "140", "none"]


def test_sort_by_text_ignores_case_and_ties_keep_the_default_order(library: Store) -> None:
    assert titles(select(library, sort=Sort("genre"))) == ["Glow", "Fall", "Rise"]
    assert titles(select(library, sort=Sort("genre", descending=True))) == [
        "Fall",
        "Rise",
        "Glow",
    ]
    assert titles(select(library, sort=Sort("artist"))) == ["Fall", "Glow", "Rise"]


def test_sort_by_key_follows_open_key(store: Store, tmp_path: Path) -> None:
    from tunedex.model.key import parse_open_key

    store.replace_library(
        Library.build(
            [
                Track(path_origin=str(tmp_path / f"{k}.mp3"), title=k, key=parse_open_key(k))
                for k in ("10m", "2d", "2m", "1d")
            ],
            (),
        )
    )

    assert titles(select(store, sort=Sort("key"))) == ["1d", "2d", "2m", "10m"]


def test_unknown_sort_field_is_named(library: Store) -> None:
    with pytest.raises(RuleError, match="colour_of_sky"):
        select(library, sort=Sort("colour_of_sky"))


def _many(store: Store, tmp_path: Path, count: int) -> None:
    store.replace_library(
        Library.build(
            [
                Track(path_origin=str(tmp_path / f"{n:03}.mp3"), title=f"{n:03}")
                for n in range(count)
            ],
            (),
        )
    )


def test_last_page_has_the_rest_and_the_total(store: Store, tmp_path: Path) -> None:
    _many(store, tmp_path, 120)

    page = select_page(store, offset=100, limit=50)

    assert [t.title for t in page.tracks] == [f"{n:03}" for n in range(100, 120)]
    assert page.total == 120


def test_page_past_the_end_is_empty(store: Store, tmp_path: Path) -> None:
    _many(store, tmp_path, 120)

    page = select_page(store, offset=500)

    assert page.tracks == ()
    assert page.total == 120


@pytest.mark.parametrize(("offset", "limit"), [(-1, None), (0, 0)])
def test_bad_paging_is_an_error(library: Store, offset: int, limit: int | None) -> None:
    with pytest.raises(ValueError, match=r"offset|limit"):
        select_page(library, offset=offset, limit=limit)


@pytest.mark.parametrize(
    "filters",
    [
        {},
        {"under": "music/techno"},
        {"playlists": ["Sets/Friday"]},
        {"where": ["bpm>125"]},
        {"sort": Sort("bpm", descending=True)},
    ],
)
def test_selecting_from_a_loaded_library_is_the_same(
    library: Store, tmp_path: Path, filters: dict[str, object]
) -> None:
    given = dict(filters)
    if "under" in given:
        given["under"] = tmp_path / str(given["under"])
    if "where" in given:
        given["where"] = [parse_where(str(w)) for w in given["where"]]  # pyright: ignore[reportGeneralTypeIssues]

    read = select(library, **given)  # pyright: ignore[reportArgumentType]
    loaded = select(library, library=library.load_library(), **given)  # pyright: ignore[reportArgumentType]

    assert [t.id for t in loaded] == [t.id for t in read]
    assert read
