"""Reading an MP3's first frame and its Xing/Info tag."""

import pytest

from support.mp3 import id3v2, mp3
from tunedex.timing.cases import TimingCase, mp3_case
from tunedex.timing.mp3 import crc16, first_frame, id3v2_end


def test_crc16_matches_the_arc_check_value() -> None:
    assert crc16(b"123456789") == 0xBB3D


@pytest.mark.parametrize(
    ("options", "case"),
    [
        ({"tag": "none"}, TimingCase.MP3_NO_INFO),
        ({}, TimingCase.MP3_LAME),
        ({"tag": "Xing"}, TimingCase.MP3_LAME),
        ({"encoder": "Lavc62.11"}, TimingCase.MP3_OTHER_ENCODER),
        ({"encoder": "Lavf58.76"}, TimingCase.MP3_OTHER_ENCODER),
        ({"crc": "wrong"}, TimingCase.MP3_UNKNOWN),
        ({"crc": "none"}, TimingCase.MP3_UNKNOWN),
        ({"tag": "VBRI"}, TimingCase.MP3_VBRI),
    ],
)
def test_timing_case_of_the_first_frame(options: dict[str, str], case: TimingCase) -> None:
    assert mp3_case(first_frame(mp3(**options))) is case  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("rate", [44100, 48000, 32000])
def test_sample_rate(rate: int) -> None:
    assert first_frame(mp3(sample_rate=rate)).sample_rate == rate


def test_frames_after_id3_tags() -> None:
    data = mp3(id3=id3v2(300_000) + id3v2(20))

    frame = first_frame(data)

    assert frame.offset == 300_010 + 30
    assert frame.encoder == "LAME3.100"


def test_id3v2_end() -> None:
    assert id3v2_end(id3v2(500)) == 510
    assert id3v2_end(b"\xff\xfb\x90\x40") is None


def test_no_frame() -> None:
    with pytest.raises(ValueError, match="no MPEG audio frame"):
        first_frame(bytes(5000))
