"""The timing case of an audio file: what decides how each app times it."""

import enum
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import mutagen

from tunedex.timing.mp3 import Frame, first_frame, id3v2_end

_open_audio = cast("Callable[[str | os.PathLike[str]], Any]", mutagen.File)  # pyright: ignore[reportUnknownMemberType]
_MutagenError = cast("type[Exception]", mutagen.MutagenError)  # pyright: ignore[reportPrivateImportUsage]

# Enough for the first two frames of any MP3, after its ID3v2 tags.
_HEAD_BYTES = 16 * 1024
_LOSSLESS_SUFFIXES = {".wav", ".wave", ".aif", ".aiff", ".aifc", ".flac"}
_MP4_SUFFIXES = {".m4a", ".mp4", ".aac", ".alac"}


class TimingCase(enum.Enum):
    """How a file's start is encoded, as far as app offsets depend on it."""

    MP3_NO_INFO = "mp3_no_info"
    """An MP3 whose first frame has no Xing/Info tag."""
    MP3_LAME = "mp3_lame"
    """An MP3 with an Info tag written by LAME, checksum right."""
    MP3_OTHER_ENCODER = "mp3_other_encoder"
    """An MP3 with an Info tag written by another encoder (Lavc, Lavf...), checksum right."""
    MP3_VBRI = "mp3_vbri"
    MP3_UNKNOWN = "mp3_unknown"
    """An MP3 whose Info tag is damaged or has no LAME extension."""
    LOSSLESS = "lossless"
    """PCM or lossless audio: WAV, AIFF, FLAC, ALAC."""
    AAC = "aac"
    OTHER = "other"
    """Any other format, such as Ogg or Opus."""

    @property
    def text(self) -> str:
        return _TEXTS[self]


_TEXTS = {
    TimingCase.MP3_NO_INFO: "MP3 without an Info frame",
    TimingCase.MP3_LAME: "MP3 with a LAME Info frame",
    TimingCase.MP3_OTHER_ENCODER: "MP3 with an Info frame by another encoder",
    TimingCase.MP3_VBRI: "MP3 with a VBRI header",
    TimingCase.MP3_UNKNOWN: "MP3 with a damaged Info frame",
    TimingCase.LOSSLESS: "lossless audio",
    TimingCase.AAC: "AAC",
    TimingCase.OTHER: "other format",
}


@dataclass(frozen=True, slots=True)
class FileTiming:
    """A file's timing case and its sample rate, when known."""

    case: TimingCase
    sample_rate: int | None


def mp3_case(frame: Frame) -> TimingCase:
    """The timing case of an MP3 from its first frame."""
    if frame.tag == "none":
        return TimingCase.MP3_NO_INFO
    if frame.tag == "VBRI":
        return TimingCase.MP3_VBRI
    if not frame.crc_ok:
        return TimingCase.MP3_UNKNOWN
    if (frame.encoder or "").startswith("LAME"):
        return TimingCase.MP3_LAME
    return TimingCase.MP3_OTHER_ENCODER


def timing_case(path: str | os.PathLike[str]) -> FileTiming | None:
    """The timing case of the audio file at ``path``; ``None`` when it cannot be read.

    The file is only read: its bytes and modification time are unchanged.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    try:
        if suffix == ".mp3":
            return _mp3(path)
        audio = _open_audio(path)
    except (OSError, ValueError, _MutagenError):
        return None
    if audio is None:
        return None
    rate = getattr(audio.info, "sample_rate", None)
    rate = rate if isinstance(rate, int) and rate > 0 else None
    if suffix in _LOSSLESS_SUFFIXES:
        return FileTiming(TimingCase.LOSSLESS, rate)
    if suffix in _MP4_SUFFIXES:
        codec = str(getattr(audio.info, "codec", ""))
        case = TimingCase.LOSSLESS if codec.startswith("alac") else TimingCase.AAC
        return FileTiming(case, rate)
    return FileTiming(TimingCase.OTHER, rate)


def _mp3(path: Path) -> FileTiming:
    with path.open("rb") as file:
        start = 0
        while True:
            file.seek(start)
            end = id3v2_end(file.read(10))
            if end is None:
                break
            start += end
        file.seek(start)
        head = file.read(_HEAD_BYTES)
    frame = first_frame(head)
    return FileTiming(mp3_case(frame), frame.sample_rate)
