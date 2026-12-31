"""``tunedex list --offset --limit`` (specs/cli)."""

import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from support.audio import tagged_copy
from tunedex.cli import app

runner = CliRunner()


@pytest.fixture
def home(tmp_path: Path) -> Path:
    music = tmp_path / "music"
    for i in range(1, 7):
        tagged_copy(music, "mp3", f"{i}.mp3", artist="X", title=f"T{i}")
    home = tmp_path / "home"
    invoke(home, "scan", str(music), "--apply", "--yes")
    return home


def invoke(home: Path, *arguments: str) -> Result:
    return runner.invoke(app, ["--home", str(home), *arguments])


def test_a_page(home: Path) -> None:
    result = invoke(home, "list", "--sort", "title", "--offset", "2", "--limit", "3")

    assert result.exit_code == 0, result.output
    assert [t for t in ("T1", "T2", "T3", "T4", "T5", "T6") if t in result.stdout] == [
        "T3", "T4", "T5"
    ]  # fmt: skip
    assert "6 tracks" in result.stdout and "showing 3 to 5" in result.stdout


def test_a_page_as_json(home: Path) -> None:
    result = invoke(home, "list", "--sort", "title", "--offset", "4", "--limit", "5", "--json")

    assert [t["title"] for t in json.loads(result.stdout)["tracks"]] == ["T5", "T6"]


def test_past_the_end(home: Path) -> None:
    result = invoke(home, "list", "--offset", "10")

    assert result.exit_code == 0
    assert "the selection has 6" in result.stdout


@pytest.mark.parametrize(("option", "value"), [("--limit", "0"), ("--offset", "-1")])
def test_bad_values(home: Path, option: str, value: str) -> None:
    result = invoke(home, "list", option, value)

    assert result.exit_code == 2
    # On GitHub Actions the error is styled, with codes inside the option's name.
    assert option in re.sub(r"\x1b\[[0-9;]*m", "", result.output)
