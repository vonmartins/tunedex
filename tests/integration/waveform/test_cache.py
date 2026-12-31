import os
from pathlib import Path

import numpy as np
import pytest

from support.waveform import seconds, wav
from tunedex.waveform import BIN_BYTES, cache
from tunedex.waveform.bins import Waveforms
from tunedex.waveform.cache import WaveformCache


def _sine(path: Path, duration: float = 2.0) -> Path:
    return wav(path, 0.5 * np.sin(2 * np.pi * 440 * seconds(duration)))


@pytest.fixture
def decodes(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    made: list[str] = []
    original = cache._make

    def counted(audio: str | os.PathLike[str]) -> Waveforms | None:
        made.append(os.fspath(audio))
        return original(audio)

    monkeypatch.setattr(cache, "_make", counted)
    return made


def test_overview_is_1024_bins_in_the_folder(tmp_path: Path) -> None:
    track = _sine(tmp_path / "a.wav")

    found = WaveformCache(tmp_path / "waves").waveform(track, "overview")

    assert found is not None
    assert found.path.parent == tmp_path / "waves"
    assert found.path.stat().st_size == 1024 * BIN_BYTES
    assert (found.bins, found.bins_per_second, found.duration_us) == (1024, None, 2_000_000)


def test_detail_has_150_bins_per_second(tmp_path: Path) -> None:
    track = _sine(tmp_path / "a.wav", 60.0)

    found = WaveformCache(tmp_path / "waves").waveform(track, "detail")

    assert found is not None
    assert (found.bins, found.bins_per_second) == (9000, 150)
    assert found.path.stat().st_size == 9000 * BIN_BYTES


def test_both_kinds_come_from_one_decode(tmp_path: Path, decodes: list[str]) -> None:
    track = _sine(tmp_path / "a.wav")
    waves = WaveformCache(tmp_path / "waves")

    first = waves.waveform(track, "overview")
    again = waves.waveform(track, "overview")
    detail = waves.waveform(track, "detail")

    assert first is not None and again is not None and detail is not None
    assert first.path == again.path
    assert len(decodes) == 1


def test_changed_file_is_decoded_again(tmp_path: Path, decodes: list[str]) -> None:
    track = _sine(tmp_path / "a.wav")
    waves = WaveformCache(tmp_path / "waves")
    before = waves.waveform(track, "overview")

    _sine(track, 3.0)
    after = waves.waveform(track, "overview")

    assert before is not None and after is not None
    assert len(decodes) == 2
    assert after.path != before.path
    assert after.duration_us == 3_000_000


def test_touched_file_is_decoded_again(tmp_path: Path, decodes: list[str]) -> None:
    track = _sine(tmp_path / "a.wav")
    waves = WaveformCache(tmp_path / "waves")
    waves.waveform(track, "overview")
    stat = track.stat()

    os.utime(track, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    waves.waveform(track, "overview")

    assert len(decodes) == 2


def test_deleted_folder_is_made_again(tmp_path: Path, decodes: list[str]) -> None:
    track = _sine(tmp_path / "a.wav")
    waves = WaveformCache(tmp_path / "waves")
    waves.waveform(track, "overview")

    for entry in (tmp_path / "waves").iterdir():
        entry.unlink()
    (tmp_path / "waves").rmdir()
    found = waves.waveform(track, "overview")

    assert found is not None and found.path.is_file()
    assert len(decodes) == 2


def test_audio_file_is_not_changed(tmp_path: Path) -> None:
    track = _sine(tmp_path / "a.wav")
    data, stat = track.read_bytes(), track.stat()

    WaveformCache(tmp_path / "waves").waveform(track, "detail")

    assert track.read_bytes() == data
    assert track.stat().st_mtime_ns == stat.st_mtime_ns


def test_missing_file_has_no_waveform_and_writes_nothing(tmp_path: Path) -> None:
    found = WaveformCache(tmp_path / "waves").waveform(tmp_path / "gone.wav", "overview")

    assert found is None
    assert not (tmp_path / "waves").exists()


def test_unreadable_file_has_no_waveform_and_writes_nothing(tmp_path: Path) -> None:
    track = tmp_path / "broken.mp3"
    track.write_bytes(b"\0" * 4000)

    found = WaveformCache(tmp_path / "waves").waveform(track, "overview")

    assert found is None
    assert not (tmp_path / "waves").exists()


def test_unknown_kind_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="kind"):
        WaveformCache(tmp_path / "waves").waveform(tmp_path / "a.wav", "spectrum")


def test_cached_tells_before_and_after(tmp_path: Path) -> None:
    track = _sine(tmp_path / "a.wav")
    waves = WaveformCache(tmp_path / "waves")

    before = waves.cached(track, "overview")
    waves.waveform(track, "overview")

    assert not before
    assert waves.cached(track, "overview") and waves.cached(track, "detail")
    assert not waves.cached(tmp_path / "none.wav", "overview")
