"""Reading the cover picture embedded in an audio file, without changing the file."""

import base64
import binascii
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import mutagen
from mutagen.flac import FLAC, Picture
from mutagen.id3 import ID3
from mutagen.mp4 import MP4Tags

from tunedex.artwork.images import ImageInfo, image_info

_open_audio = cast("Callable[[str | os.PathLike[str]], Any]", mutagen.File)  # pyright: ignore[reportUnknownMemberType]
_MutagenError = cast("type[Exception]", mutagen.MutagenError)  # pyright: ignore[reportPrivateImportUsage]

FRONT_COVER = 3  # the picture type of a front cover, in ID3 and FLAC


@dataclass(frozen=True, slots=True)
class Cover:
    """An embedded picture: its bytes as stored in the file, and what kind of image it is."""

    data: bytes
    info: ImageInfo


def read_cover(path: str | os.PathLike[str]) -> Cover | None:
    """The file's cover: its first front-cover picture, else its first picture.

    Pictures that are not JPEG, PNG, GIF or WebP images are skipped. ``None`` when no
    picture is left, or the file is not an audio file mutagen reads.
    Errors opening the file (a missing file, no permission) raise ``OSError``.
    """
    try:
        audio = _open_audio(path)
    except _MutagenError as error:
        if isinstance(error.__context__, OSError):
            raise error.__context__ from None
        return None
    if audio is None:
        return None
    covers = [
        (kind, Cover(data, info))
        for kind, data in _pictures(audio)
        if (info := image_info(data)) is not None
    ]
    front = next((cover for kind, cover in covers if kind == FRONT_COVER), None)
    return front or (covers[0][1] if covers else None)


def _pictures(audio: Any) -> list[tuple[int | None, bytes]]:
    """The file's pictures in file order, each with its picture type when the format has one."""
    found: list[tuple[int | None, bytes]] = []
    if isinstance(audio, FLAC):
        flac: Any = audio
        pictures = cast("list[Any]", flac.pictures)
        found += [(int(p.type), bytes(p.data)) for p in pictures]
    tags: Any = getattr(audio, "tags", None)
    if isinstance(tags, ID3):
        id3: Any = tags
        frames = cast("list[Any]", id3.getall("APIC"))
        found += [(int(frame.type), bytes(frame.data)) for frame in frames]
    elif isinstance(tags, MP4Tags):
        # MP4 covers have no picture type: the first one is the cover.
        mp4: Any = tags
        covers = cast("list[Any]", mp4.get("covr") or [])
        found += [(None, bytes(cover)) for cover in covers]
    elif tags is not None and hasattr(tags, "get"):
        values = cast("list[str]", tags.get("metadata_block_picture") or [])  # Vorbis comments
        for value in values:
            try:
                picture: Any = Picture(base64.b64decode(value))
            except (binascii.Error, ValueError, _MutagenError):
                continue
            found.append((int(picture.type), bytes(picture.data)))
    return found
