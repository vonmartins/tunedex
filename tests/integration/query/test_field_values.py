"""The values of a field among the selected tracks (specs/library-query)."""

import datetime

import pytest

from tunedex import query
from tunedex.model.enrich import EnrichOutcome, EnrichState
from tunedex.model.key import parse_open_key
from tunedex.model.playlist import Playlist
from tunedex.model.track import Track
from tunedex.planning.errors import InvalidArgumentError
from tunedex.query import FieldValue, Selection, parse_where
from tunedex.store import Store

TRIED = datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC)


def add(store: Store, *tracks: Track) -> list[Track]:
    for track in tracks:
        store.add_track(track)
    return list(tracks)


def track(name: str, **fields: object) -> Track:
    return Track(path_origin=f"/music/{name}.mp3", **fields)  # type: ignore[arg-type]


def values(store: Store, field: str, **selection: object) -> list[tuple[object, int]]:
    found = query.field_values(store, field, Selection(**selection))  # type: ignore[arg-type]
    return [(v.value, v.count) for v in found.values]


def test_genres_of_a_playlist(store: Store) -> None:
    genres = ["Techno", "Techno", "House", None, "Techno"]
    tracks = add(store, *(track(str(n), genre=g) for n, g in enumerate(genres)))
    add(store, track("outside", genre="Disco"))
    store.add_node(Playlist(name="Friday", entries=tuple(t.id for t in tracks)))

    found = query.field_values(store, "genre", Selection(playlists=("Friday",)))

    assert found.values == (FieldValue("Techno", 3), FieldValue("House", 1))
    assert (found.field, found.total, found.empty) == ("genre", 2, 1)


def test_unknown_field(store: Store) -> None:
    with pytest.raises(InvalidArgumentError, match="mood"):
        query.field_values(store, "mood")


def test_case_folded(store: Store) -> None:
    add(store, track("a", genre="Techno"), track("b", genre="techno"), track("c", genre="Techno"))

    assert values(store, "genre") == [("Techno", 3)]
    assert len(query.select(store, where=(parse_where("genre=Techno"),))) == 3


def test_tags(store: Store) -> None:
    add(store, track("a", tags=("peak", "dark", "Peak")), track("b", tags=("peak",)))

    assert values(store, "tags") == [("peak", 2), ("dark", 1)]


def test_key_in_open_key(store: Store) -> None:
    add(store, track("a", key=parse_open_key("1m")), track("b", key=parse_open_key("1m")))

    assert values(store, "key") == [("1m", 2)]


def test_limit_keeps_the_total(store: Store) -> None:
    add(store, *(track(str(n), artist=f"Artist {n:03}") for n in range(90)))

    found = query.field_values(store, "artist", limit=5)

    assert len(found.values) == 5
    assert found.total == 90
    assert found.values[0] == FieldValue("Artist 000", 1)


def test_limit_below_one(store: Store) -> None:
    with pytest.raises(InvalidArgumentError, match="limit"):
        query.field_values(store, "genre", limit=0)


def test_numbers_ordered_by_count_then_value(store: Store) -> None:
    add(store, *(track(str(n), bpm=b) for n, b in enumerate([128.0, 124.0, 128.0, 99.5])))

    assert values(store, "bpm") == [(128.0, 2), (99.5, 1), (124.0, 1)]


def test_every_value_selects_its_count(store: Store) -> None:
    """``field=value`` with each listed value selects exactly its count (design: agreement)."""

    def enriched(outcome: EnrichOutcome) -> EnrichState:
        recognized = outcome is EnrichOutcome.RECOGNIZED
        recording = "0b8c1d2e-3f40-4a5b-8c6d-7e8f9a0b1c2d" if recognized else None
        return EnrichState(outcome=outcome, tried_at=TRIED, recording_id=recording)

    add(
        store,
        track("a", genre="Techno", tags=("peak", "Dark"), key=parse_open_key("1m"), bpm=128.0,
              enrich=enriched(EnrichOutcome.RECOGNIZED)),
        track("b", genre="techno", tags=("dark",), key=parse_open_key("1m"), bpm=128,
              enrich=enriched(EnrichOutcome.NOT_RECOGNIZED)),
        track("c", genre="Deep House", tags=("warm up",), key=parse_open_key("8d"), bpm=122.5),
        track("d", genre="Drum & Bass", bpm=174.0, enrich=enriched(EnrichOutcome.RECOGNIZED)),
        track("e"),
    )  # fmt: skip

    for field in ("genre", "tags", "key", "bpm", "enrich"):
        found = query.field_values(store, field)
        assert found.values, field
        for value in found.values:
            selected = query.select(store, where=(parse_where(f"{field}={value.value}"),))
            assert len(selected) == value.count, (field, value)
        assert sum(v.count for v in found.values) >= len(query.select(store)) - found.empty
