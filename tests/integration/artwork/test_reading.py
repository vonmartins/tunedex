import hashlib
from pathlib import Path

import pytest

from support.audio import CLIPS, FORMATS, picture_copy
from support.images import jpeg, png
from tunedex.artwork import read_cover

FRONT, BACK = 3, 4


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("fmt", [f for f in FORMATS if f != "m4a"])
def test_front_cover_chosen(tmp_path: Path, fmt: str) -> None:
    back, front = png(10, 10), jpeg(20, 20)
    path = picture_copy(tmp_path, fmt, [(BACK, back), (FRONT, front)])
    before = digest(path)

    cover = read_cover(path)

    assert cover is not None
    assert cover.data == front
    assert cover.info.media_type == "image/jpeg"
    assert digest(path) == before


def test_m4a_takes_the_first_cover(tmp_path: Path) -> None:
    first, second = png(10, 10), jpeg(20, 20)
    path = picture_copy(tmp_path, "m4a", [(FRONT, first), (FRONT, second)])

    cover = read_cover(path)

    assert cover is not None
    assert cover.data == first


@pytest.mark.parametrize("fmt", FORMATS)
def test_first_picture_without_a_front_cover(tmp_path: Path, fmt: str) -> None:
    path = picture_copy(tmp_path, fmt, [(BACK, png(7, 7))])

    cover = read_cover(path)

    assert cover is not None
    assert (cover.info.width, cover.info.height) == (7, 7)


@pytest.mark.parametrize("fmt", FORMATS)
def test_no_picture(fmt: str) -> None:
    assert read_cover(CLIPS / f"silence.{fmt}") is None


@pytest.mark.parametrize("fmt", FORMATS)
def test_not_an_image_is_skipped(tmp_path: Path, fmt: str) -> None:
    path = picture_copy(tmp_path, fmt, [(FRONT, b"this is no image")])

    assert read_cover(path) is None


@pytest.mark.parametrize(
    "name", ["tagged-v24.mp3", "tagged-v23-v1.mp3", "tagged.flac", "tagged.wav", "tagged.aiff"]
)
def test_committed_fixtures_have_their_png(name: str) -> None:
    cover = read_cover(CLIPS / name)

    assert cover is not None
    assert (cover.info.media_type, cover.info.width, cover.info.height) == ("image/png", 16, 16)


def test_not_audio_is_no_cover(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("hello", encoding="utf-8")

    assert read_cover(path) is None


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        read_cover(tmp_path / "gone.mp3")
