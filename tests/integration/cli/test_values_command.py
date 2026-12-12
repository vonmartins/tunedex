"""``tunedex values`` (specs/cli)."""

import json
from pathlib import Path

from typer.testing import CliRunner, Result

from tunedex.cli import app
from tunedex.model.track import Track
from tunedex.store import Store

runner = CliRunner()


def invoke(tmp_path: Path, *arguments: str) -> Result:
    return runner.invoke(app, ["--home", str(tmp_path / "home"), *arguments])


def library(tmp_path: Path) -> None:
    (tmp_path / "home").mkdir()
    genres = ["Techno"] * 4 + ["House"] * 2 + ["Disco", None]
    with Store.open(tmp_path / "home" / "library.db") as store:
        for n, genre in enumerate(genres):
            store.add_track(Track(path_origin=f"/music/{n}.mp3", genre=genre))


def test_genres_printed(tmp_path: Path) -> None:
    library(tmp_path)

    result = invoke(tmp_path, "values", "genre", "--limit", "2")

    assert result.exit_code == 0, result.output
    lines = result.stdout.splitlines()
    assert [line.split(maxsplit=1) for line in lines[:2]] == [["4", "Techno"], ["2", "House"]]
    assert lines[2] == "3 values, 1 track without one"


def test_json_with_a_selection(tmp_path: Path) -> None:
    library(tmp_path)

    result = invoke(tmp_path, "values", "genre", "--where", "genre!=Techno", "--json")

    document = json.loads(result.stdout)
    assert document["values"] == [{"value": "House", "count": 2}, {"value": "Disco", "count": 1}]
    assert (document["total"], document["empty"]) == (2, 1)


def test_unknown_field(tmp_path: Path) -> None:
    library(tmp_path)

    result = invoke(tmp_path, "values", "mood")

    assert result.exit_code == 1
    assert "unknown field 'mood'" in result.output
