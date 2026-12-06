"""The first frame of an MP3 and its Xing/Info tag, which decide how apps time the file."""

import struct
from dataclasses import dataclass


def crc16(data: bytes) -> int:
    """CRC-16/ARC, the checksum of the LAME tag."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


_BITRATES = {
    True: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    False: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
_RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


@dataclass(frozen=True, slots=True)
class Frame:
    """The first MPEG audio frame of a file and its Xing/Info tag, if any."""

    offset: int
    """Byte offset of the frame in the data it was found in."""
    size: int
    sample_rate: int
    tag: str
    """``"Xing"``, ``"Info"``, ``"VBRI"`` or ``"none"``."""
    lame_offset: int | None
    """Offset of the LAME extension within the frame."""
    encoder: str | None
    crc_ok: bool | None
    """Whether the LAME tag's checksum is right; ``None`` without a LAME extension."""


def id3v2_end(data: bytes) -> int | None:
    """Where the audio starts after an ID3v2 tag at the start of ``data``; ``None`` without one.

    ``data`` needs only the tag's 10-byte header.
    """
    if len(data) < 10 or data[:3] != b"ID3":
        return None
    size = 0
    for byte in data[6:10]:
        size = (size << 7) | (byte & 0x7F)
    return size + 10 + (10 if data[5] & 0x10 else 0)


def _frame_header(data: bytes) -> tuple[int, int, int] | None:
    """Size, side-info length and sample rate of a Layer III frame header, or None."""
    if len(data) < 4 or data[0] != 0xFF or (data[1] & 0xE0) != 0xE0:
        return None
    version, layer = (data[1] >> 3) & 3, (data[1] >> 1) & 3
    bitrate_index, rate_index = data[2] >> 4, (data[2] >> 2) & 3
    if version == 1 or layer != 1 or bitrate_index in (0, 15) or rate_index == 3:
        return None
    mpeg1 = version == 3
    rate = _RATES[version][rate_index]
    bitrate = _BITRATES[mpeg1][bitrate_index] * 1000
    size = (144 if mpeg1 else 72) * bitrate // rate + ((data[2] >> 1) & 1)
    mono = (data[3] >> 6) == 3
    side = (17 if mono else 32) if mpeg1 else (9 if mono else 17)
    return size, side, rate


def first_frame(data: bytes) -> Frame:
    """Find the first frame after any ID3v2 tags and read its Xing/Info tag.

    A frame counts only when another frame header follows it. ``ValueError`` when
    ``data`` holds no such frame.
    """
    offset = 0
    while (end := id3v2_end(data[offset:])) is not None:
        offset += end
    while offset < len(data) - 4:
        header = _frame_header(data[offset : offset + 4])
        if header and _frame_header(data[offset + header[0] : offset + header[0] + 4]):
            break
        offset += 1
    else:
        raise ValueError("no MPEG audio frame found")
    size, side, rate = header
    frame = data[offset : offset + size]
    start = 4 + side
    tag = frame[start : start + 4]
    if tag in (b"Xing", b"Info"):
        (flags,) = struct.unpack(">I", frame[start + 4 : start + 8])
        lame = start + 8 + sum(n for bit, n in ((1, 4), (2, 4), (4, 100), (8, 4)) if flags & bit)
        encoder = frame[lame : lame + 9].decode("latin1").rstrip("\0 ") or None
        crc_ok = None
        if len(frame) >= lame + 36:
            (stored,) = struct.unpack(">H", frame[lame + 34 : lame + 36])
            crc_ok = crc16(frame[: lame + 34]) == stored
        return Frame(offset, size, rate, tag.decode(), lame, encoder, crc_ok)
    kind = "VBRI" if frame[36:40] == b"VBRI" else "none"
    return Frame(offset, size, rate, kind, None, None, None)
