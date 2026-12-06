"""Minimal MP3 files built byte by byte, for the timing cases: no encoder needed."""

import struct

from tunedex.timing.mp3 import crc16

# MPEG-1 Layer III, 128 kbps, no padding, joint stereo; the rate index comes after.
_RATE_BITS = {44100: 0b00, 48000: 0b01, 32000: 0b10}


def _frame(sample_rate: int) -> bytearray:
    header = bytes([0xFF, 0xFB, 0x90 | (_RATE_BITS[sample_rate] << 2), 0x40])
    size = 144 * 128_000 // sample_rate
    return bytearray(header + bytes(size - 4))


def mp3(
    *,
    tag: str = "Info",
    encoder: str = "LAME3.100",
    crc: str = "right",
    sample_rate: int = 44100,
    frames: int = 3,
    id3: bytes = b"",
) -> bytes:
    """An MP3 whose first frame carries ``tag`` ("Info", "Xing", "VBRI" or "none").

    ``crc`` is "right", "wrong" or "none" (no LAME extension).
    """
    first = _frame(sample_rate)
    side = 4 + 32
    if tag in ("Info", "Xing"):
        first[side : side + 8] = tag.encode() + struct.pack(">I", 0x0F)
        lame = side + 8 + 4 + 4 + 100 + 4
        if crc != "none":
            first[lame : lame + 9] = encoder.encode().ljust(9, b"\0")
            value = crc16(bytes(first[: lame + 34]))
            if crc == "wrong":
                value ^= 0xFFFF
            first[lame + 34 : lame + 36] = struct.pack(">H", value)
    elif tag == "VBRI":
        first[36:40] = b"VBRI"
    rest = b"".join(bytes(_frame(sample_rate)) for _ in range(frames - 1))
    return id3 + bytes(first) + rest


def id3v2(payload_size: int) -> bytes:
    """An ID3v2.4 tag of ``payload_size`` zero bytes."""
    size = bytes((payload_size >> shift) & 0x7F for shift in (21, 14, 7, 0))
    return b"ID3\x04\x00\x00" + size + bytes(payload_size)
