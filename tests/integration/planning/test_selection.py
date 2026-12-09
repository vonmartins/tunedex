"""Track plans on a selection (specs/rpc-server, timing-shift, tag-writing, file-renaming)."""

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from tunedex.planning import Engine, InvalidArgumentError
from tunedex.query import Selection, parse_where
from tunedex.rules.ruleset import defaults
from tunedex.store import NotFoundError, Store


@pytest.fixture
def dirty(store: Store, library: dict[str, Any]) -> dict[str, Any]:
    """The conftest library with a URL in every title, so that every track has a fix."""
    for name in ("a", "b", "c"):
        track = library[name]
        store.update_track(dataclasses.replace(track, title=f"{track.title} (x.com)"))
    return library


def fixed(engine: Engine, **kwargs: Any) -> list[str]:
    return sorted(c.path for c in engine.plan_fix(defaults(), **kwargs).tracks)


def test_fix_of_chosen_ids(engine: Engine, dirty: dict[str, Any]) -> None:
    chosen = Selection(tracks=(str(dirty["a"].id), str(dirty["c"].id)))
    plan = engine.plan_fix(defaults(), selection=chosen)
    assert sorted(c.path for c in plan.tracks) == ["/music/a.mp3", "/music/c.mp3"]
    assert plan.title == "fix tags of 2 tracks"


def test_fix_of_a_playlist(engine: Engine, dirty: dict[str, Any]) -> None:
    assert fixed(engine, selection=Selection(playlists=("House/Warm",))) == ["/music/b.mp3"]


def test_fix_with_where_and_search(engine: Engine, dirty: dict[str, Any]) -> None:
    chosen = Selection(where=(parse_where("artist=Artist"),), search="b")
    assert fixed(engine, selection=chosen) == ["/music/b.mp3"]


def test_no_selection_covers_every_track(engine: Engine, dirty: dict[str, Any]) -> None:
    plan = engine.plan_fix(defaults())
    assert len(plan.tracks) == 3
    assert plan.title == "fix tags"


def test_under_alone_is_unchanged(engine: Engine, dirty: dict[str, Any]) -> None:
    assert fixed(engine, under="/music") == fixed(engine)
    assert fixed(engine, under="/elsewhere") == []


def test_under_and_selection_together(engine: Engine, dirty: dict[str, Any]) -> None:
    chosen = Selection(tracks=(str(dirty["a"].id),))
    assert fixed(engine, under="/music", selection=chosen) == ["/music/a.mp3"]
    assert fixed(engine, under="/elsewhere", selection=chosen) == []


def test_unknown_id_fails(engine: Engine, dirty: dict[str, Any]) -> None:
    with pytest.raises(NotFoundError):
        engine.plan_fix(defaults(), selection=Selection(tracks=("nope",)))
    with pytest.raises(InvalidArgumentError):
        engine.plan_fix(defaults(), selection=Selection(tracks=()))


def test_shift_of_chosen_tracks(engine: Engine, library: dict[str, Any]) -> None:
    # Only a has a cue: naming a and b shifts a; naming b alone shifts nothing.
    both = Selection(tracks=(str(library["a"].id), str(library["b"].id)))
    plan = engine.plan_shift(-26_000, selection=both)
    assert [c.path for c in plan.tracks] == ["/music/a.mp3"]
    assert engine.plan_shift(-26_000, selection=Selection(tracks=(str(library["b"].id),))).empty


def test_shift_keeps_its_own_filters(engine: Engine, library: dict[str, Any]) -> None:
    chosen = Selection(search="a")
    plan = engine.plan_shift(10_000, selection=chosen, playlists=["Techno/Peak"])
    assert [c.path for c in plan.tracks] == ["/music/a.mp3"]


def test_selection_scope_in_titles(engine: Engine, library: dict[str, Any], tmp_path: Path) -> None:
    one = Selection(tracks=(str(library["a"].id),))
    assert engine.plan_write_tags(selection=one).title == "write tags of 1 track"
    renamed = engine.plan_rename(selection=one)
    assert renamed.title == "rename files of 1 track to {artist} - {title}"
    assert engine.plan_write_tags(under=tmp_path).title == f"write tags under {tmp_path}"
