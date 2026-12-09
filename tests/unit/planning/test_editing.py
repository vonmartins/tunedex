"""Checking and planning edits by hand (specs/track-editing)."""

from typing import Any

import pytest

from tunedex.model.key import Key, Mode
from tunedex.model.track import Track
from tunedex.planning import InvalidArgumentError
from tunedex.planning.editing import EDIT, check_edit, plan_edit


def track(name: str, **fields: Any) -> Track:
    return Track(path_origin=f"/music/{name}.mp3", **fields)


def planned(values: dict[str, Any], *tracks: Track, **tags: Any) -> list[dict[str, Any]]:
    plan = plan_edit(check_edit(values, **tags), tracks)
    return [{f.field: (f.before, f.after) for f in change.fields} for change in plan.tracks]


def test_genre_on_two_tracks() -> None:
    a, b = track("a", genre="House"), track("b", genre="House")
    plan = plan_edit(check_edit({"genre": "Techno"}), [a, b])
    assert [c.path for c in plan.tracks] == ["/music/a.mp3", "/music/b.mp3"]
    assert all(f.by == EDIT for c in plan.tracks for f in c.fields)
    assert [op.track.genre for op in plan.operations] == ["Techno", "Techno"]


def test_year_and_clear() -> None:
    a = track("a", year=2019, comment="old")
    assert planned({"year": 2024, "comment": None}, a) == [
        {"year": (2019, 2024), "comment": ("old", None)}
    ]


def test_already_set_is_no_change() -> None:
    assert planned({"genre": "Techno"}, track("a", genre="Techno")) == []


def test_key_in_any_notation() -> None:
    a_minor = Key(tonic=9, mode=Mode.MINOR)
    assert check_edit({"key": "Am"}).values["key"] == a_minor
    assert check_edit({"key": "1m"}).values["key"] == a_minor


def test_color_and_bpm_as_the_model_holds_them() -> None:
    checked = check_edit({"color": "#ff0000", "bpm": 128})
    assert checked.values == {"color": "#FF0000", "bpm": 128.0}


@pytest.mark.parametrize(
    ("values", "named"),
    [
        ({"path": "/x.mp3"}, "path"),
        ({"duration_us": 1}, "duration_us"),
        ({"tags": ["a"]}, "tags"),
        ({"rating": 7}, "rating"),
        ({"energy": -1}, "energy"),
        ({"key": "H minor"}, "key"),
        ({"bpm": 0}, "bpm"),
        ({"year": "soon"}, "year"),
        ({"year": 2024.5}, "year"),
        ({"color": "red"}, "color"),
    ],
)
def test_refused_values(values: dict[str, Any], named: str) -> None:
    with pytest.raises(InvalidArgumentError, match=named):
        check_edit(values)


def test_tags_added_keep_order() -> None:
    warm, peak = track("a", tags=("warmup",)), track("b", tags=("peak", "dark"))
    assert planned({}, warm, peak, add_tags=["peak"]) == [
        {"tags": (("warmup",), ("warmup", "peak"))}
    ]


def test_tags_removed() -> None:
    assert planned({}, track("a", tags=("peak", "dark")), remove_tags=["dark"]) == [
        {"tags": (("peak", "dark"), ("peak",))}
    ]


def test_same_tag_both_ways() -> None:
    with pytest.raises(InvalidArgumentError, match="peak"):
        check_edit({}, add_tags=["peak"], remove_tags=["peak"])


def test_empty_tag() -> None:
    with pytest.raises(InvalidArgumentError):
        check_edit({}, add_tags=[" "])


def test_nothing_to_change() -> None:
    with pytest.raises(InvalidArgumentError, match="changes nothing"):
        check_edit({})
