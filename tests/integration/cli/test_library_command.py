"""``tunedex library`` and ``tunedex scan`` without a folder (specs/cli)."""

import json
from pathlib import Path

from typer.testing import CliRunner, Result

from support.audio import tagged_copy
from tunedex.cli import app
from tunedex.model.paths import normalize_path

runner = CliRunner()


def invoke(tmp_path: Path, *arguments: str) -> Result:
    return runner.invoke(app, ["--home", str(tmp_path / "home"), *arguments])


def test_folder_added_listed_and_scanned(tmp_path: Path) -> None:
    music = tmp_path / "music"
    tagged_copy(music, "mp3", "a.mp3", title="A")

    added = invoke(tmp_path, "library", "add", str(music), "--apply", "--yes")
    listed = invoke(tmp_path, "library", "--json")
    scanned = invoke(tmp_path, "scan", "--apply", "--yes")
    tracks = invoke(tmp_path, "list", "--json")

    assert added.exit_code == 0, added.output
    assert json.loads(listed.stdout)["folders"] == [
        {"path": normalize_path(str(music)), "found": True, "main": True}
    ]
    assert scanned.exit_code == 0, scanned.output
    assert "scan library folders" in scanned.stdout
    assert [t["title"] for t in json.loads(tracks.stdout)["tracks"]] == ["A"]


def test_folder_removed(tmp_path: Path) -> None:
    music = tmp_path / "music"
    music.mkdir()
    invoke(tmp_path, "library", "add", str(music), "--apply", "--yes")

    removed = invoke(tmp_path, "library", "remove", str(music), "--apply", "--yes")
    listed = invoke(tmp_path, "library")

    assert removed.exit_code == 0, removed.output
    assert "No library folders" in listed.stdout


def test_scan_without_folders(tmp_path: Path) -> None:
    result = invoke(tmp_path, "scan")

    assert result.exit_code == 1
    assert "no library folders" in result.output


def test_main_folder_from_the_cli(tmp_path: Path) -> None:
    music, big = tmp_path / "music", tmp_path / "big"
    music.mkdir()
    big.mkdir()
    invoke(tmp_path, "library", "add", str(music), str(big), "--apply", "--yes")

    chosen = invoke(tmp_path, "library", "main", str(big), "--apply", "--yes")
    listed = invoke(tmp_path, "library")

    assert chosen.exit_code == 0, chosen.output
    assert listed.stdout.splitlines() == [
        normalize_path(str(music)),
        f"{normalize_path(str(big))}  (main)",
    ]


def test_folders_is_gone(tmp_path: Path) -> None:
    result = invoke(tmp_path, "folders")

    assert result.exit_code == 2
