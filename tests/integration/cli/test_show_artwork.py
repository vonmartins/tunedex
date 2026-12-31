"""``tunedex show --artwork`` (specs/cli)."""

import json
from pathlib import Path

from typer.testing import CliRunner, Result

from support.audio import picture_copy, tagged_copy
from support.images import jpeg
from tunedex.cli import app

runner = CliRunner()
FRONT = 3


def invoke(tmp_path: Path, *arguments: str) -> Result:
    return runner.invoke(app, ["--home", str(tmp_path / "home"), *arguments])


def library(tmp_path: Path) -> tuple[Path, Path, bytes]:
    music = tmp_path / "music"
    image = jpeg(16, 8)
    covered = picture_copy(music, "mp3", [(FRONT, image)], name="a.mp3")
    bare = tagged_copy(music, "flac", "b.flac", title="B")
    invoke(tmp_path, "library", "add", str(music), "--apply", "--yes")
    invoke(tmp_path, "scan", "--apply", "--yes")
    return covered, bare, image


def test_cover_saved(tmp_path: Path) -> None:
    covered, _, image = library(tmp_path)
    target = tmp_path / "cover.jpg"
    before = covered.read_bytes()

    result = invoke(tmp_path, "show", str(covered), "--artwork", str(target))

    assert result.exit_code == 0, result.output
    assert target.read_bytes() == image
    assert "image/jpeg, 16x8" in result.stdout
    assert covered.read_bytes() == before


def test_cover_in_json(tmp_path: Path) -> None:
    covered, _, _ = library(tmp_path)
    target = tmp_path / "cover.jpg"

    result = invoke(tmp_path, "show", str(covered), "--artwork", str(target), "--json")

    artwork = json.loads(result.stdout)["artwork"]
    assert artwork == {"path": str(target), "media_type": "image/jpeg", "width": 16, "height": 8}


def test_no_cover(tmp_path: Path) -> None:
    _, bare, _ = library(tmp_path)
    target = tmp_path / "cover.jpg"

    result = invoke(tmp_path, "show", str(bare), "--artwork", str(target))

    assert result.exit_code == 1
    assert "the track has no cover" in result.output
    assert not target.exists()


def test_file_exists(tmp_path: Path) -> None:
    covered, _, _ = library(tmp_path)
    target = tmp_path / "cover.jpg"
    target.write_bytes(b"mine")

    result = invoke(tmp_path, "show", str(covered), "--artwork", str(target))

    assert result.exit_code == 1
    assert "cover.jpg" in result.output
    assert target.read_bytes() == b"mine"
