"""``tunedex organize`` (specs/cli)."""

import json
from pathlib import Path

from typer.testing import CliRunner, Result

from support.audio import tagged_copy
from tunedex.cli import app
from tunedex.model.paths import normalize_path

runner = CliRunner()


def invoke(tmp_path: Path, *arguments: str) -> Result:
    return runner.invoke(app, ["--home", str(tmp_path / "home"), *arguments])


def library(tmp_path: Path) -> Path:
    music = tmp_path / "music"
    tagged_copy(music / "dl", "mp3", "x.mp3", genre="Techno", artist="A", title="B")
    (music / "dl" / "cover.jpg").write_bytes(b"x" * 2048)
    invoke(tmp_path, "folders", "add", str(music), "--apply", "--yes")
    invoke(tmp_path, "scan", "--apply", "--yes")
    return music


def test_dry_run(tmp_path: Path) -> None:
    music = library(tmp_path)

    result = invoke(tmp_path, "organize", "--pattern", "{genre}/{artist} - {title}")

    assert result.exit_code == 0, result.output
    assert "Techno" in result.stdout and "A - B.mp3" in result.stdout
    assert (music / "dl" / "x.mp3").is_file()


def test_clean(tmp_path: Path) -> None:
    library(tmp_path)

    result = invoke(tmp_path, "organize", "--clean", "--json")

    document = json.loads(result.stdout)
    assert [Path(f["path"]).name for f in document["trash"]] == ["cover.jpg"]
    assert any("not brought back by a snapshot restore" in w for w in document["warnings"])


def test_apply_to_a_named_folder(tmp_path: Path) -> None:
    library(tmp_path)
    big = tmp_path / "big"
    big.mkdir()

    result = invoke(tmp_path, "organize", "--to", str(big), "--apply", "--yes")
    listed = invoke(tmp_path, "list", "--json")

    assert result.exit_code == 0, result.output
    assert [t["path"] for t in json.loads(listed.stdout)["tracks"]] == [
        normalize_path(str(big / "Techno" / "A - B.mp3"))
    ]


def test_bad_pattern(tmp_path: Path) -> None:
    library(tmp_path)

    result = invoke(tmp_path, "organize", "--pattern", "{genre}//{title}")

    assert result.exit_code == 1
    assert "empty folder name" in result.output


def test_unsorted(tmp_path: Path) -> None:
    music = library(tmp_path)
    tagged_copy(music / "dl", "mp3", "z.mp3", title="C")
    invoke(tmp_path, "scan", "--apply", "--yes")
    (tmp_path / "home" / "rules.yaml").write_text("organize: {unsorted: Inbox}\n")

    configured = invoke(tmp_path, "organize", "--json")
    given = invoke(tmp_path, "organize", "--unsorted", "Later", "--json")

    assert configured.exit_code == 0, configured.output
    paths = [t["path"] for t in json.loads(configured.stdout)["tracks"]]
    assert normalize_path(str(music / "Inbox" / "z.mp3")) in paths
    later = [t["path"] for t in json.loads(given.stdout)["tracks"]]
    assert normalize_path(str(music / "Later" / "z.mp3")) in later
