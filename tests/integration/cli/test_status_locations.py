"""The app locations in ``tunedex status`` (specs/cli)."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from support.mixxx import MixxxDatabase
from tunedex.cli import app
from tunedex.model.paths import normalize_path
from tunedex.query import locations

runner = CliRunner()


@pytest.fixture
def mixxx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "mixxx"
    MixxxDatabase(folder / "mixxxdb.sqlite").close()
    monkeypatch.setattr(locations, "default_mixxx_location", lambda: folder)
    monkeypatch.setattr(locations, "default_beets_library", lambda: tmp_path / "none.db")
    return folder / "mixxxdb.sqlite"


def test_mixxx_found(tmp_path: Path, mixxx: Path) -> None:
    result = runner.invoke(app, ["--home", str(tmp_path / "home"), "status"])

    line = next(line for line in result.stdout.splitlines() if "Mixxx" in line)
    assert normalize_path(str(mixxx)) in line and line.endswith("found")
    beets = next(line for line in result.stdout.splitlines() if "beets" in line)
    assert beets.endswith("not found")


def test_locations_as_json(tmp_path: Path, mixxx: Path) -> None:
    result = runner.invoke(app, ["--home", str(tmp_path / "home"), "status", "--json"])

    found = {entry["name"]: entry for entry in json.loads(result.stdout)["locations"]}
    assert found["mixxx"]["found"] is True
    assert found["beets"]["found"] is False
