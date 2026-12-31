"""``tunedex waveforms`` without the optional packages (specs/cli)."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from tunedex import waveform
from tunedex.cli import app


def test_extra_not_installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(waveform, "available", lambda: False)

    result = CliRunner().invoke(app, ["--home", str(tmp_path / "home"), "waveforms"])

    assert result.exit_code == 1
    assert "tunedex[waveforms]" in result.output
    assert not (tmp_path / "home" / "cache").exists()
