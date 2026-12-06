"""``tunedex import rekordbox`` (specs/cli)."""

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

from support.audio import CLIPS, tagged_copy
from support.mp3 import mp3
from support.rekordbox import RekordboxXml, playlist
from tunedex.cli import app
from tunedex.store import Store

runner = CliRunner()


def test_import_from_an_export(tmp_path: Path) -> None:
    xml = RekordboxXml()
    xml.nodes = [playlist("Peak", [xml.add_track("/music/a.mp3", Name="A")])]
    path = xml.write(tmp_path / "rekordbox.xml")
    before = path.read_bytes(), path.stat().st_mtime_ns

    result = runner.invoke(
        app,
        ["--home", str(tmp_path / "home"), "import", "rekordbox", str(path), "--apply", "--yes"],
    )

    assert result.exit_code == 0, result.stderr
    assert "Applied." in result.stdout
    with Store.open(tmp_path / "home" / "library.db") as store:
        assert [t.title for t in store.list_tracks()] == ["A"]
        assert [n.name for n in store.children()] == ["Rekordbox"]
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_not_a_rekordbox_xml(tmp_path: Path) -> None:
    path = tmp_path / "collection.nml"
    path.write_text('<?xml version="1.0"?><NML VERSION="19"/>', encoding="utf-8")

    result = runner.invoke(
        app, ["--home", str(tmp_path / "home"), "import", "rekordbox", str(path)]
    )

    assert result.exit_code == 1
    assert "collection.nml is not a Rekordbox XML export" in result.stderr
    assert result.stderr.count("\n") == 1


def test_missing_file_as_json(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "--home",
            str(tmp_path / "home"),
            "import",
            "rekordbox",
            str(tmp_path / "x.xml"),
            "--json",
        ],
    )

    assert result.exit_code == 1
    assert json.loads(result.stderr)["error"]["code"] == "not_found"


def test_missing_argument(tmp_path: Path) -> None:
    result = runner.invoke(app, ["--home", str(tmp_path / "home"), "import", "rekordbox"])

    assert result.exit_code == 2
    assert not (tmp_path / "home" / "library.db").exists()


def test_collection_from_another_computer(tmp_path: Path) -> None:
    here = tmp_path / "from-pc"
    tagged_copy(here, "mp3", name="a.mp3", title="A")
    xml = RekordboxXml()
    xml.add_track("C:/Users/DJ/Music/a.mp3", Name="A")
    xml.add_track("C:/Users/DJ/Music/b.mp3", Name="B")
    path = xml.write(tmp_path / "rekordbox.xml")

    result = runner.invoke(
        app,
        [
            "--home",
            str(tmp_path / "home"),
            "import",
            "rekordbox",
            str(path),
            "--find-in",
            str(here),
            "--apply",
            "--yes",
        ],
    )

    assert result.exit_code == 0, result.stderr
    with Store.open(tmp_path / "home" / "library.db") as store:
        (track,) = store.list_tracks()
    assert (track.title, Path(track.path)) == ("A", (here / "a.mp3").absolute())


def mixed_library(tmp_path: Path) -> Path:
    """10 tracks with cues: 6 MP3 with a LAME header, 3 FLAC and 1 MP3 by Lavf."""
    music = tmp_path / "music"
    music.mkdir()
    xml = RekordboxXml(version="7.3.0")
    files: list[Path] = []
    for n in range(6):
        files.append(music / f"lame{n}.mp3")
        files[-1].write_bytes(mp3())
    for n in range(3):
        files.append(music / f"lossless{n}.flac")
        shutil.copyfile(CLIPS / "silence.flac", files[-1])
    files.append(music / "lavf.mp3")
    files[-1].write_bytes(mp3(encoder="Lavf58.76"))
    for file in files:
        xml.add_mark(xml.add_track(file.as_posix()), "1.000", num=0)
    xml.add_track((music / "no-cues.mp3").as_posix())
    return xml.write(tmp_path / "rekordbox.xml")


def test_mixed_library_timing(tmp_path: Path) -> None:
    path = mixed_library(tmp_path)
    home = ["--home", str(tmp_path / "home")]

    document = json.loads(
        runner.invoke(app, [*home, "import", "rekordbox", str(path), "--json"]).stdout
    )
    text = runner.invoke(app, [*home, "import", "rekordbox", str(path)]).stdout

    assert document["timing"] == {
        "corrected": 9,
        "not_corrected": [
            {
                "reason": "no_offset_for_case",
                "detail": "MP3 with an Info frame by another encoder",
                "tracks": 1,
                "text": "no offset is measured for MP3 with an Info frame by another encoder",
            }
        ],
    }
    assert "Timing: 9 tracks corrected, 1 not corrected\n" in text
    assert (
        "  1 not corrected: no offset is measured for MP3 with an Info frame by another encoder"
        in text
    )


def test_plan_without_times_says_nothing_about_timing(tmp_path: Path) -> None:
    xml = RekordboxXml()
    xml.add_track("/music/a.mp3", Name="A")
    path = xml.write(tmp_path / "rekordbox.xml")
    home = ["--home", str(tmp_path / "home")]

    document = json.loads(
        runner.invoke(app, [*home, "import", "rekordbox", str(path), "--json"]).stdout
    )
    text = runner.invoke(app, [*home, "import", "rekordbox", str(path)]).stdout

    assert document["timing"] is None
    assert "Timing" not in text
