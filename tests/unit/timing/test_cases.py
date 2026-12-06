"""The timing case of an audio file, read without changing it."""

import shutil
from pathlib import Path

import pytest

from support.audio import CLIPS
from support.mp3 import id3v2, mp3
from tunedex.timing import FileTiming, TimingCase, timing_case


def test_lame_header(tmp_path: Path) -> None:
    path = tmp_path / "a.mp3"
    path.write_bytes(mp3())

    assert timing_case(path) == FileTiming(TimingCase.MP3_LAME, 44100)


def test_id3_tag_before_the_audio(tmp_path: Path) -> None:
    path = tmp_path / "a.mp3"
    path.write_bytes(mp3(tag="none", sample_rate=48000, id3=id3v2(300_000)))

    assert timing_case(path) == FileTiming(TimingCase.MP3_NO_INFO, 48000)


def test_missing_and_unreadable_files(tmp_path: Path) -> None:
    (tmp_path / "noise.mp3").write_bytes(bytes(4000))
    (tmp_path / "noise.flac").write_bytes(bytes(4000))

    assert timing_case(tmp_path / "missing.mp3") is None
    assert timing_case(tmp_path / "noise.mp3") is None
    assert timing_case(tmp_path / "noise.flac") is None


@pytest.mark.parametrize(
    ("name", "case"),
    [
        ("silence.wav", TimingCase.LOSSLESS),
        ("silence.aiff", TimingCase.LOSSLESS),
        ("silence.flac", TimingCase.LOSSLESS),
        ("silence.m4a", TimingCase.AAC),
        ("silence.ogg", TimingCase.OTHER),
    ],
)
def test_other_formats(name: str, case: TimingCase) -> None:
    assert timing_case(CLIPS / name) == FileTiming(case, 8000)


def test_alac_is_lossless(tmp_path: Path) -> None:
    if shutil.which("ffmpeg") is None:
        pytest.skip("needs ffmpeg")
    import subprocess

    path = tmp_path / "a.m4a"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(CLIPS / "silence.wav"), "-c:a", "alac", str(path)],
        check=True,
    )

    assert timing_case(path) == FileTiming(TimingCase.LOSSLESS, 8000)


def test_reading_changes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "a.mp3"
    path.write_bytes(mp3(id3=id3v2(1000)))
    before = (path.read_bytes(), path.stat().st_mtime_ns)

    timing_case(path)

    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
