"""Mixxx beat grids: its protobuf messages to and from canonical grids.

Mixxx stores ``BeatGrid-2.0`` (constant tempo) and ``BeatMap-1.0`` (one entry per beat)
messages; positions are in frames. Only the fields used here are decoded and written.
"""

import struct
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from tunedex.model.beatgrid import BeatGrid, BeatMarker

BEAT_GRID = "BeatGrid-2.0"
BEAT_MAP = "BeatMap-1.0"
# ``Source`` enum of beats.proto and keys.proto.
SOURCE_USER = 2


class ProtobufError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class _Field:
    number: int
    wire: int
    value: int | bytes


def _fields(data: bytes) -> Iterator[_Field]:
    """The fields of one protobuf message, in order (varint, 64-bit, bytes, 32-bit)."""
    position = 0
    while position < len(data):
        key, position = _varint(data, position)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, position = _varint(data, position)
            yield _Field(number, wire, value)
        elif wire == 1:
            yield _Field(number, wire, data[position : position + 8])
            position += 8
        elif wire == 2:
            length, position = _varint(data, position)
            yield _Field(number, wire, data[position : position + length])
            position += length
        elif wire == 5:
            yield _Field(number, wire, data[position : position + 4])
            position += 4
        else:
            raise ProtobufError(f"unsupported wire type {wire}")
        if position > len(data):
            raise ProtobufError("message is truncated")


def _varint(data: bytes, position: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        if position >= len(data):
            raise ProtobufError("varint is truncated")
        byte = data[position]
        position += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, position
        shift += 7


def _int32(value: int | bytes) -> int:
    if not isinstance(value, int):
        raise ProtobufError("expected a varint")
    value &= (1 << 64) - 1
    return value - (1 << 64) if value >= 1 << 63 else value


def _message(value: int | bytes) -> bytes:
    if not isinstance(value, bytes):
        raise ProtobufError("expected a nested message")
    return value


def _beat(data: bytes) -> tuple[int, bool]:
    frame, enabled = 0, True
    for field in _fields(data):
        if field.number == 1:
            frame = _int32(field.value)
        elif field.number == 2:
            enabled = bool(_int32(field.value))
    return frame, enabled


def decode_grid(data: bytes) -> tuple[float, int]:
    """BPM and first-beat frame of a ``BeatGrid-2.0`` message."""
    bpm: float | None = None
    first = 0
    for field in _fields(data):
        if field.number == 1:
            for inner in _fields(_message(field.value)):
                if inner.number == 1 and inner.wire == 1 and isinstance(inner.value, bytes):
                    (bpm,) = struct.unpack("<d", inner.value)
        elif field.number == 2:
            first, _ = _beat(_message(field.value))
    if bpm is None:
        raise ProtobufError("the grid has no BPM")
    return bpm, first


def decode_map(data: bytes) -> list[int]:
    """Frames of the enabled beats of a ``BeatMap-1.0`` message."""
    frames: list[int] = []
    for field in _fields(data):
        if field.number == 1:
            frame, enabled = _beat(_message(field.value))
            if enabled:
                frames.append(frame)
    return sorted(frames)


def grid_from_mixxx(version: str, data: bytes, sample_rate: int) -> BeatGrid | None:
    """The canonical grid of a Mixxx beats blob; ``None`` for an empty beat map.

    Raises ``ProtobufError`` for damaged data and ``KeyError`` for unknown versions.
    """
    if version == BEAT_GRID:
        bpm, first = decode_grid(data)
        if bpm <= 0:
            return None
        interval = 60 * sample_rate / bpm
        index = 0
        while first + index * interval < 0:  # keep markers inside the track
            index += 1
        position = round((first + index * interval) / sample_rate * 1_000_000)
        return BeatGrid(markers=(BeatMarker(position_us=position, bpm=bpm, beat=index % 4 + 1),))
    if version == BEAT_MAP:
        return _grid_from_beats(decode_map(data), sample_rate)
    raise KeyError(version)


def _grid_from_beats(frames: list[int], sample_rate: int) -> BeatGrid | None:
    """One marker at the start of every run of equally spaced beats (within one frame).

    Each marker's BPM is the average over its run.
    """
    frames = sorted({f for f in frames if f >= 0})
    if len(frames) < 2:
        return None
    runs: list[tuple[int, int]] = []  # (first beat index, last beat index)
    spacing = frames[1] - frames[0]
    start = 0
    for index in range(1, len(frames) - 1):
        step = frames[index + 1] - frames[index]
        if abs(step - spacing) > 1:
            runs.append((start, index))
            start, spacing = index, step
    runs.append((start, len(frames) - 1))
    markers = tuple(
        BeatMarker(
            position_us=round(frames[first] / sample_rate * 1_000_000),
            bpm=60 * sample_rate * (last - first) / (frames[last] - frames[first]),
            beat=first % 4 + 1,
        )
        for first, last in runs
    )
    return BeatGrid(markers=markers)


# Encoding


def encode_varint(value: int) -> bytes:
    """A protobuf varint; negative numbers take ten bytes, as int32 fields require."""
    out = bytearray()
    value &= (1 << 64) - 1
    while True:
        byte = value & 0x7F
        value >>= 7
        if not value:
            out.append(byte)
            return bytes(out)
        out.append(byte | 0x80)


def encode_field(number: int, value: int | bytes | float) -> bytes:
    """A varint (``int``), length-delimited (``bytes``) or double (``float``) field."""
    if isinstance(value, float):
        return encode_varint(number << 3 | 1) + struct.pack("<d", value)
    if isinstance(value, bytes):
        return encode_varint(number << 3 | 2) + encode_varint(len(value)) + value
    return encode_varint(number << 3) + encode_varint(value)


def _encode_beat(frame: int) -> bytes:
    return encode_field(1, frame) + encode_field(3, SOURCE_USER)


def encode_grid(bpm: float, first_frame: int) -> bytes:
    """A ``BeatGrid-2.0`` message set by the user."""
    tempo = encode_field(1, float(bpm)) + encode_field(2, SOURCE_USER)
    return encode_field(1, tempo) + encode_field(2, _encode_beat(first_frame))


def encode_map(frames: list[int]) -> bytes:
    """A ``BeatMap-1.0`` message with one enabled beat per frame."""
    return b"".join(encode_field(1, _encode_beat(frame)) for frame in frames)


def grid_to_mixxx(
    grid: BeatGrid, sample_rate: int, duration_frames: int | None
) -> tuple[str, bytes] | None:
    """The beats version and blob for ``grid``.

    One marker becomes a constant grid. Several become a beat map that runs to the end
    of the track, so they need ``duration_frames``; without it the result is ``None``.
    """
    markers = _without_redundant(grid.markers)
    if len(markers) == 1:
        (marker,) = markers
        return BEAT_GRID, encode_grid(marker.bpm, _frame(marker.position_us, sample_rate))
    if duration_frames is None:
        return None
    frames: list[int] = []
    for index, marker in enumerate(markers):
        start = marker.position_us * sample_rate / 1_000_000
        end = (
            markers[index + 1].position_us * sample_rate / 1_000_000
            if index + 1 < len(markers)
            else duration_frames
        )
        interval = 60 * sample_rate / marker.bpm
        beat = 0
        # A beat less than half a beat before the next marker is that marker's own beat.
        last = end - 0.5 if index + 1 == len(markers) else end - interval / 2
        while (position := start + beat * interval) < last:
            frames.append(round(position))
            beat += 1
    return BEAT_MAP, encode_map(frames)


_SAME_BPM = 0.005
_ON_THE_GRID_US = 2_000
"""How far a marker may be from where the grid before it puts a beat and still continue
it: Rekordbox writes positions rounded to the millisecond."""


def _without_redundant(markers: Sequence[BeatMarker]) -> list[BeatMarker]:
    """``markers`` without those that only continue the grid before them.

    Rekordbox often describes a constant grid with several markers at the same BPM, each
    where the one before predicts a beat. Kept, they make Mixxx see tempo changes.
    """
    kept = [markers[0]]
    for marker in markers[1:]:
        anchor = kept[-1]
        period_us = 60_000_000 / anchor.bpm
        beats = (marker.position_us - anchor.position_us) / period_us
        drift_us = abs(marker.position_us - anchor.position_us - round(beats) * period_us)
        if abs(marker.bpm - anchor.bpm) > _SAME_BPM or drift_us > _ON_THE_GRID_US:
            kept.append(marker)
    return kept


def _frame(position_us: int, sample_rate: int) -> int:
    return round(position_us * sample_rate / 1_000_000)
