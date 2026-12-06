"""``tunedex shift`` (specs/cli)."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from tunedex.cli import app
from tunedex.cli.shift import parse_ms
from tunedex.model.beatgrid import BeatGrid, BeatMarker
from tunedex.model.cue import Cue, CueKind
from tunedex.model.track import Track
from tunedex.store import Store

runner = CliRunner()


def invoke(tmp_path: Path, *arguments: str, stdin: str | None = None) -> Result:
    return runner.invoke(app, ["--home", str(tmp_path / "home"), *arguments], input=stdin)


@pytest.fixture
def library(tmp_path: Path) -> dict[str, Track]:
    cue = Cue(kind=CueKind.HOT, start_us=1_000_000, slot=0)
    grid = BeatGrid(markers=(BeatMarker(position_us=500_000, bpm=128.0),))
    tracks = {
        "cued": Track(path_origin="/music/a.mp3", artist="Rødhåd", cues=(cue,)),
        "gridded": Track(path_origin="/music/b.mp3", artist="Rødhåd", beatgrid=grid),
        "bare": Track(path_origin="/music/c.mp3", artist="Rødhåd"),
        "other": Track(path_origin="/music/d.mp3", artist="Other", cues=(cue,)),
    }
    (tmp_path / "home").mkdir()
    with Store.open(tmp_path / "home" / "library.db") as store:
        for track in tracks.values():
            store.add_track(track)
    return tracks


def stored(tmp_path: Path) -> dict[str, Track]:
    with Store.open(tmp_path / "home" / "library.db") as store:
        return {t.path: t for t in store.list_tracks()}


def test_dry_run(tmp_path: Path, library: dict[str, Track]) -> None:
    before = stored(tmp_path)

    result = invoke(tmp_path, "shift", "-26", "--where", "artist=Rødhåd", "--json")

    assert result.exit_code == 0, result.stderr
    document = json.loads(result.stdout)
    assert document["title"] == "shift times by -26 ms"
    assert [t["path"] for t in document["tracks"]] == ["/music/a.mp3", "/music/b.mp3"]
    (cues,) = document["tracks"][0]["fields"]
    assert cues["after"][0]["start_us"] == 974_000
    assert stored(tmp_path) == before


def test_applied(tmp_path: Path, library: dict[str, Track]) -> None:
    result = invoke(tmp_path, "shift", "-26", "--where", "artist=Rødhåd", "--apply", "--yes")

    assert result.exit_code == 0, result.stderr
    assert "Applied." in result.stdout
    tracks = stored(tmp_path)
    assert tracks["/music/a.mp3"].cues[0].start_us == 974_000
    grid = tracks["/music/b.mp3"].beatgrid
    assert grid is not None
    assert grid.markers[0].position_us == 474_000
    assert tracks["/music/d.mp3"].cues[0].start_us == 1_000_000
    snapshots = invoke(tmp_path, "snapshot", "list", "--json")
    assert len(json.loads(snapshots.stdout)["snapshots"]) == 1


@pytest.mark.parametrize(
    ("amount", "message"),
    [
        ("0", "must not be zero"),
        ("2500", "at most 1000 ms"),
        ("-1000.5", "at most 1000 ms"),
        ("1.0005", "more than three decimals"),
        ("soon", "not a number"),
        ("nan", "not a number"),
    ],
)
def test_amount_refused(
    tmp_path: Path, library: dict[str, Track], amount: str, message: str
) -> None:
    before = stored(tmp_path)

    result = invoke(tmp_path, "shift", amount, "--json")

    assert result.exit_code == 1
    error = json.loads(result.stderr)["error"]
    assert error["code"] == "invalid_argument"
    assert message in error["message"]
    assert stored(tmp_path) == before


@pytest.mark.parametrize(
    ("text", "offset_us"), [("-26", -26_000), ("25.057", 25_057), ("+1000", 1_000_000)]
)
def test_amounts(text: str, offset_us: int) -> None:
    assert parse_ms(text) == offset_us


def test_negative_amount_is_the_argument(tmp_path: Path, library: dict[str, Track]) -> None:
    result = invoke(tmp_path, "shift", "-25.057")

    assert result.exit_code == 0, result.stderr
    assert "shift times by -25.057 ms" in result.stdout
