"""How much later each app places a time than the file's timeline, by timing case.

Offsets are samples at the file's sample rate. They come from the timing kit
(``scripts/timing_kit.py``): each app analyzed tracks whose first beat is known, and
the offset is the app's first beat minus its first beat on the kit's WAV, so the
analyzer's own bias cancels out. Only offsets that real files confirm are listed;
for any other case the app's times are taken unchanged.
"""

import enum
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass

from tunedex.timing.cases import FileTiming, TimingCase

TABLE_VERSION = 1
"""Recorded with each correction, so a later table can recompute it."""

# Mixxx 2.x with its MAD decoder: measured on Linux (kit, 2026-12-06): +25.1 ms with a
# LAME Info frame (the encoder's whole 576 + 529 delay is kept), -0.7 ms without an
# Info frame. Real files agree on the difference with Rekordbox. Windows uses the same
# decoder; macOS decodes MP3 with CoreAudio and is not measured.
MIXXX = {TimingCase.LOSSLESS: 0, TimingCase.MP3_NO_INFO: 0, TimingCase.MP3_LAME: 1105}

# Rekordbox: measured with 7.3.0 on Windows (kit, two analyses, 2026-12-06): +24.0 ms
# without an Info frame (2 x 529), +50.0 ms with a LAME Info frame (one more frame of
# 1152). Real files from 7.2.14, 7.2.19 and 7.3.0 agree. Mixxx's own Rekordbox import,
# written in 2019 against Rekordbox 5, applies the same difference.
REKORDBOX = {TimingCase.LOSSLESS: 0, TimingCase.MP3_NO_INFO: 1058, TimingCase.MP3_LAME: 2210}

LOSSLESS_ONLY = {TimingCase.LOSSLESS: 0}

MIXXX_PLATFORMS = ("linux", "win32")
_PLATFORMS = {"darwin": "macOS", "linux": "Linux", "win32": "Windows"}
REKORDBOX_VERSIONS = range(5, 8)


class Reason(enum.Enum):
    """Why a track's times were not corrected."""

    NO_OFFSET_FOR_CASE = "no_offset_for_case"
    FILE_MISSING = "file_missing"
    FILE_UNREADABLE = "file_unreadable"
    UNMEASURED_PLATFORM = "unmeasured_platform"
    UNMEASURED_VERSION = "unmeasured_version"


@dataclass(frozen=True, slots=True)
class Offsets:
    """One app's offsets as they apply here, and why any case is missing."""

    app: str
    by_case: Mapping[TimingCase, int]
    limited: Reason | None = None
    """Set when only some cases apply because of the platform or the app's version."""
    detail: str | None = None
    """What limited the offsets, for people, such as "Mixxx on macOS"."""


@dataclass(frozen=True, slots=True)
class Correction:
    """How a track's times were moved between an app's timeline and the file's."""

    offset_us: int
    """Microseconds the app places times later; 0 when not corrected."""
    timing: FileTiming | None
    samples: int | None = None
    """The table's offset in samples, when corrected."""
    reason: Reason | None = None
    """Why not corrected; ``None`` when corrected."""
    detail: str | None = None
    """What the reason is about: the timing case, platform or version, for people."""

    @property
    def corrected(self) -> bool:
        return self.reason is None


def offset_us(samples: int, sample_rate: int) -> int:
    """``samples`` at ``sample_rate`` in whole microseconds, rounded to the nearest."""
    return (samples * 1_000_000 + sample_rate // 2) // sample_rate


def mixxx_offsets(platform: str | None = None) -> Offsets:
    """Mixxx's offsets on ``platform``, by default the system tunedex runs on."""
    platform = sys.platform if platform is None else platform
    if platform in MIXXX_PLATFORMS:
        return Offsets("mixxx", MIXXX)
    name = _PLATFORMS.get(platform, platform)
    return Offsets("mixxx", LOSSLESS_ONLY, Reason.UNMEASURED_PLATFORM, f"Mixxx on {name}")


def rekordbox_offsets(product: str | None, version: str | None) -> Offsets:
    """Rekordbox's offsets for an XML export whose ``PRODUCT`` gives ``product`` and ``version``."""
    match = re.match(r"\s*(\d+)", version or "")
    is_rekordbox = (product or "").strip().lower() == "rekordbox"
    if is_rekordbox and match and int(match.group(1)) in REKORDBOX_VERSIONS:
        return Offsets("rekordbox", REKORDBOX)
    detail = " ".join(part for part in (product, version) if part) or "unknown"
    return Offsets("rekordbox", LOSSLESS_ONLY, Reason.UNMEASURED_VERSION, detail)


def correction(offsets: Offsets, timing: FileTiming | None, *, exists: bool = True) -> Correction:
    """The correction of a file with ``timing`` in the app of ``offsets``.

    ``timing`` is ``None`` for a file that is missing (``exists`` false) or unreadable.
    """
    if timing is None:
        return Correction(
            0, None, reason=Reason.FILE_MISSING if not exists else Reason.FILE_UNREADABLE
        )
    samples = offsets.by_case.get(timing.case)
    if samples is None:
        if offsets.limited is not None:
            return Correction(0, timing, reason=offsets.limited, detail=offsets.detail)
        return Correction(0, timing, reason=Reason.NO_OFFSET_FOR_CASE, detail=timing.case.text)
    if samples == 0:
        return Correction(0, timing, samples=0)
    if timing.sample_rate is None:
        return Correction(0, timing, reason=Reason.FILE_UNREADABLE)
    return Correction(offset_us(samples, timing.sample_rate), timing, samples=samples)
