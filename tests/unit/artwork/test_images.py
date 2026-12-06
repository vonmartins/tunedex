import struct

import pytest

from support.images import jpeg, png
from tunedex.artwork.images import image_info


def test_png_size() -> None:
    info = image_info(png(500, 300))

    assert info is not None
    assert (info.media_type, info.extension, info.width, info.height) == (
        "image/png",
        "png",
        500,
        300,
    )


def test_jpeg_size_after_other_segments() -> None:
    info = image_info(jpeg(1400, 1200))

    assert info is not None
    assert (info.media_type, info.width, info.height) == ("image/jpeg", 1400, 1200)


def test_gif_size() -> None:
    info = image_info(b"GIF89a" + struct.pack("<HH", 32, 16) + b"\x00" * 8)

    assert info is not None
    assert (info.media_type, info.width, info.height) == ("image/gif", 32, 16)


@pytest.mark.parametrize(
    ("chunk", "size"),
    [
        (b"VP8 " + b"\x00" * 10 + struct.pack("<HH", 640, 480), (640, 480)),
        (b"VP8L" + b"\x00" * 5 + struct.pack("<I", (639) | (479 << 14)), (640, 480)),
        (
            b"VP8X" + b"\x00" * 8 + (639).to_bytes(3, "little") + (479).to_bytes(3, "little"),
            (640, 480),
        ),
    ],
)
def test_webp_sizes(chunk: bytes, size: tuple[int, int]) -> None:
    info = image_info(b"RIFF\x00\x00\x00\x00WEBP" + chunk)

    assert info is not None
    assert (info.media_type, (info.width, info.height)) == ("image/webp", size)


def test_unknown_bytes_are_not_an_image() -> None:
    assert image_info(b"not an image at all") is None
    assert image_info(b"") is None


def test_truncated_jpeg_has_no_size() -> None:
    info = image_info(b"\xff\xd8\xff\xe0\x00")

    assert info is not None
    assert (info.width, info.height) == (None, None)
