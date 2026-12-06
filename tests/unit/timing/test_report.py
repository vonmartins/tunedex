"""Reporting which tracks' times were corrected."""

from tunedex.timing import FileTiming, TimingCase
from tunedex.timing.report import TimingReport
from tunedex.timing.table import correction, mixxx_offsets, rekordbox_offsets


def test_mixed_library() -> None:
    offsets = rekordbox_offsets("rekordbox", "7.3.0")
    report = TimingReport()
    files = [TimingCase.MP3_LAME] * 6 + [TimingCase.LOSSLESS] * 3
    files += [TimingCase.MP3_OTHER_ENCODER]
    for case in files:
        report.add("rekordbox", correction(offsets, FileTiming(case, 44100)))

    assert report.to_json() == {
        "corrected": 9,
        "not_corrected": [
            {
                "reason": "no_offset_for_case",
                "detail": "MP3 with an Info frame by another encoder",
                "tracks": 1,
                "text": "no offset is measured for MP3 with an Info frame by another encoder",
            }
        ],
    }
    assert report.lines() == [
        "Timing: 9 tracks corrected, 1 not corrected",
        "  1 not corrected: no offset is measured for MP3 with an Info frame by another encoder",
    ]


def test_reasons_with_their_platform_version_or_file() -> None:
    report = TimingReport()
    lame = FileTiming(TimingCase.MP3_LAME, 44100)
    old = rekordbox_offsets("rekordbox", "4.2")
    report.add("rekordbox", correction(old, lame), old.detail)
    mac = mixxx_offsets("darwin")
    report.add("mixxx", correction(mac, lame), mac.detail)
    report.add("mixxx", correction(mac, None, exists=False))

    assert [line.strip() for line in report.lines()[1:]] == [
        "1 not corrected: the file is not on this computer",
        "1 not corrected: no offset is measured for this app on darwin",
        "1 not corrected: no offset is measured for rekordbox 4.2",
    ]


def test_empty() -> None:
    assert TimingReport().empty
