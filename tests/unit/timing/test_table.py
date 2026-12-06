"""The measured offsets and which of them apply."""

import pytest

from tunedex.timing import FileTiming, TimingCase
from tunedex.timing.table import (
    Reason,
    correction,
    mixxx_offsets,
    offset_us,
    rekordbox_offsets,
)

LAME_44 = FileTiming(TimingCase.MP3_LAME, 44100)
REKORDBOX_7 = rekordbox_offsets("rekordbox", "7.3.0")


def test_offset_in_microseconds() -> None:
    found = correction(REKORDBOX_7, LAME_44)

    assert (found.samples, found.offset_us, found.corrected) == (2210, 50_113, True)


def test_other_sample_rate() -> None:
    found = correction(mixxx_offsets("linux"), FileTiming(TimingCase.MP3_LAME, 48000))

    assert (found.samples, found.offset_us) == (1105, 23_021)


def test_rounding() -> None:
    assert offset_us(1058, 44100) == 23_991
    assert offset_us(1, 3) == 333_333


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_mixxx_on_measured_platforms(platform: str) -> None:
    assert correction(mixxx_offsets(platform), LAME_44).offset_us == 25_057


def test_mixxx_on_macos_corrects_only_lossless() -> None:
    offsets = mixxx_offsets("darwin")

    assert correction(offsets, LAME_44).reason is Reason.UNMEASURED_PLATFORM
    assert correction(offsets, FileTiming(TimingCase.LOSSLESS, 44100)).corrected


@pytest.mark.parametrize(
    ("product", "version", "applies"),
    [
        ("rekordbox", "7.3.0", True),
        ("rekordbox", "6.8.5", True),
        ("rekordbox", "5.8.6", True),
        ("rekordbox", "4.2", False),
        ("rekordbox", "8.0.0", False),
        ("Lexicon", "1.10", False),
        (None, None, False),
    ],
)
def test_rekordbox_versions(product: str | None, version: str | None, applies: bool) -> None:
    found = correction(rekordbox_offsets(product, version), LAME_44)

    assert found.corrected is applies
    if not applies:
        assert found.reason is Reason.UNMEASURED_VERSION


@pytest.mark.parametrize(
    "case",
    [
        TimingCase.MP3_OTHER_ENCODER,
        TimingCase.MP3_VBRI,
        TimingCase.MP3_UNKNOWN,
        TimingCase.AAC,
        TimingCase.OTHER,
    ],
)
def test_untrusted_cases_are_not_corrected(case: TimingCase) -> None:
    found = correction(REKORDBOX_7, FileTiming(case, 44100))

    assert (found.offset_us, found.reason) == (0, Reason.NO_OFFSET_FOR_CASE)


def test_missing_and_unreadable_files() -> None:
    assert correction(REKORDBOX_7, None, exists=False).reason is Reason.FILE_MISSING
    assert correction(REKORDBOX_7, None).reason is Reason.FILE_UNREADABLE


def test_lossless_is_corrected_by_zero() -> None:
    found = correction(REKORDBOX_7, FileTiming(TimingCase.LOSSLESS, None))

    assert (found.offset_us, found.corrected) == (0, True)
