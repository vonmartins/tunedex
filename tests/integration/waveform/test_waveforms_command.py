"""``tunedex waveforms`` (specs/cli)."""

import json
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner, Result

from support.waveform import seconds, wav
from tunedex.cli import app
from tunedex.waveform import cache

runner = CliRunner()


@pytest.fixture
def home(tmp_path: Path) -> Path:
    music = tmp_path / "music"
    for name in ("a", "b"):
        wav(music / f"{name}.wav", 0.5 * np.sin(2 * np.pi * 440 * seconds(2.0)))
    home = tmp_path / "home"
    ok(home, "scan", str(music), "--apply", "--yes")
    return home


def ok(home: Path, *arguments: str) -> Result:
    result = runner.invoke(app, ["--home", str(home), *arguments])
    assert result.exit_code == 0, result.output
    return result


def test_cache_warmed_and_reused(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = ok(home, "waveforms")
    decoded: list[object] = []
    monkeypatch.setattr(cache, "_make", lambda audio: decoded.append(audio))
    second = ok(home, "waveforms")

    assert "Made 4 waveforms; 0 already cached." in first.stdout
    assert "Made 0 waveforms; 4 already cached." in second.stdout
    assert decoded == []
    assert len(list((home / "cache" / "waveforms").glob("*.overview"))) == 2


def test_as_json(home: Path, tmp_path: Path) -> None:
    track = str(tmp_path / "music" / "a.wav")

    result = ok(home, "waveforms", "--track", track, "--kind", "overview", "--json")

    (entry,) = json.loads(result.stdout)["waveforms"]
    assert entry["kind"] == "overview" and entry["bins"] == 1024
    assert entry["bins_per_second"] is None and entry["duration_us"] == 2_000_000
    assert Path(entry["path"]).is_file()


def test_missing_file(home: Path, tmp_path: Path) -> None:
    (tmp_path / "music" / "b.wav").unlink()

    result = ok(home, "waveforms")

    assert "1 track has no waveform" in result.stdout
    assert "b.wav" in result.stdout


def test_bad_kind(home: Path) -> None:
    result = runner.invoke(app, ["--home", str(home), "waveforms", "--kind", "big"])

    assert result.exit_code == 1
