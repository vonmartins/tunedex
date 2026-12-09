"""``tunedex edit`` and the track selection options (specs/cli)."""

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner, Result

from tunedex.cli import app
from tunedex.model.playlist import Playlist
from tunedex.model.track import Track
from tunedex.store import Store

runner = CliRunner()


def invoke(tmp_path: Path, *arguments: str) -> Result:
    return runner.invoke(app, ["--home", str(tmp_path / "home"), *arguments])


@pytest.fixture
def library(tmp_path: Path) -> dict[str, Track]:
    music = tmp_path / "music"
    tracks = {
        "a": Track(path_origin=str(music / "a.mp3"), artist="Alpha", title="Rise [x.com]"),
        "b": Track(path_origin=str(music / "b.mp3"), artist="Beta", title="Fall [x.com]"),
        "c": Track(path_origin=str(music / "c.mp3"), artist="Rødhåd", title="Glow", year=2021),
    }
    (tmp_path / "home").mkdir()
    with Store.open(tmp_path / "home" / "library.db") as store:
        for track in tracks.values():
            store.add_track(track)
        store.add_node(Playlist(name="Friday", entries=(tracks["a"].id, tracks["c"].id)))
    return tracks


def stored(tmp_path: Path) -> dict[str, Track]:
    with Store.open(tmp_path / "home" / "library.db") as store:
        return {Path(t.path).name: t for t in store.list_tracks()}


def planned(result: Result) -> dict[str, Any]:
    assert result.exit_code == 0, result.stderr
    return json.loads(result.stdout)


def names(document: dict[str, Any]) -> list[str]:
    return sorted(Path(t["path"]).name for t in document["tracks"])


# Selection options


def test_list_by_track_path(tmp_path: Path, library: dict[str, Track]) -> None:
    result = invoke(tmp_path, "list", "--track", str(tmp_path / "music" / "a.mp3"), "--json")
    assert names(planned(result)) == ["a.mp3"]


def test_unknown_track(tmp_path: Path, library: dict[str, Track]) -> None:
    result = invoke(tmp_path, "fix", "--track", str(tmp_path / "music" / "none.mp3"))
    assert result.exit_code == 1
    assert "none.mp3" in result.stderr


def test_fix_of_chosen_tracks(tmp_path: Path, library: dict[str, Track]) -> None:
    result = invoke(tmp_path, "fix", "-t", str(library["b"].id), "--json")
    assert names(planned(result)) == ["b.mp3"]


def test_combined_options(tmp_path: Path, library: dict[str, Track]) -> None:
    result = invoke(tmp_path, "list", "--search", "rodhad", "--where", "year>=2020", "--json")
    assert names(planned(result)) == ["c.mp3"]
    result = invoke(tmp_path, "rename", "-p", "Friday", "--search", "alpha", "--json")
    assert planned(result)["title"].startswith("rename files of 1 track")


# tunedex edit


def test_dry_run(tmp_path: Path, library: dict[str, Track]) -> None:
    before = stored(tmp_path)
    track = str(library["a"].id)

    result = invoke(
        tmp_path, "edit", "--track", track, "--set", "genre=Techno", "--set", "year=2024"
    )

    assert result.exit_code == 0, result.stderr
    assert "genre" in result.stdout and "2024" in result.stdout
    assert stored(tmp_path) == before


def test_applied_to_a_playlist(tmp_path: Path, library: dict[str, Track]) -> None:
    result = invoke(tmp_path, "edit", "-p", "Friday", "--add-tag", "peak", "--apply", "--yes")

    assert result.exit_code == 0, result.stderr
    after = stored(tmp_path)
    assert (after["a.mp3"].tags, after["b.mp3"].tags, after["c.mp3"].tags) == (
        ("peak",),
        (),
        ("peak",),
    )
    snapshots = invoke(tmp_path, "snapshot", "list", "library")
    assert snapshots.exit_code == 0 and snapshots.stdout.strip()


def test_cleared_field(tmp_path: Path, library: dict[str, Track]) -> None:
    result = invoke(tmp_path, "edit", "-t", str(library["c"].id), "--clear", "year", "--json")
    document = planned(result)
    (change,) = document["tracks"]
    assert change["fields"] == [{"field": "year", "before": 2021, "after": None, "by": "edit"}]


def test_key_and_numbers(tmp_path: Path, library: dict[str, Track]) -> None:
    track = str(library["a"].id)
    result = invoke(tmp_path, "edit", "-t", track, "--set", "key=Am", "--set", "bpm=128", "--json")
    fields = {f["field"]: f["after"] for f in planned(result)["tracks"][0]["fields"]}
    assert fields["bpm"] == 128.0
    assert fields["key"] is not None


@pytest.mark.parametrize(
    ("arguments", "named"),
    [
        (["--set", "rating=9"], "rating"),
        (["--set", "year=soon"], "year"),
        (["--set", "path=/x.mp3"], "path"),
        (["--set", "genre"], "FIELD=VALUE"),
        (["--set", "genre=A", "--clear", "genre"], "twice"),
    ],
)
def test_value_refused(
    tmp_path: Path, library: dict[str, Track], arguments: list[str], named: str
) -> None:
    before = stored(tmp_path)
    result = invoke(tmp_path, "edit", "-t", str(library["a"].id), *arguments)
    assert result.exit_code == 1
    assert named in result.stderr
    assert stored(tmp_path) == before


def test_no_selection(tmp_path: Path, library: dict[str, Track]) -> None:
    result = invoke(tmp_path, "edit", "--set", "genre=Techno")
    assert result.exit_code == 1
    assert "choose the tracks" in result.stderr


def test_nothing_to_change(tmp_path: Path, library: dict[str, Track]) -> None:
    result = invoke(tmp_path, "edit", "-t", str(library["a"].id))
    assert result.exit_code == 1
    assert "changes nothing" in result.stderr
