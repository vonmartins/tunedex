import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from timing_kit import (
    FIRST_BEAT_S,
    LAME_TOTAL_DELAY,
    PERIOD_S,
    case_letter,
    crc16,
    first_frame,
    fix_command,
    header_variants,
    kick,
    parse_serato_beatgrid,
    reference_frames,
    rekordbox_grids,
    shift_ms,
    traktor_grids,
)


def test_crc16_matches_the_arc_check_value() -> None:
    assert crc16(b"123456789") == 0xBB3D


def test_kick_starts_on_its_first_sample() -> None:
    samples = kick(44100)
    assert abs(samples[0]) > 0.1


@pytest.mark.parametrize("rate", [44100, 48000])
def test_first_kick_is_exactly_at_one_second(rate: int) -> None:
    frames = reference_frames(rate)
    left = struct.unpack(f"<{len(frames) // 2}h", frames)[::2]
    first = next(i for i, value in enumerate(left) if value != 0)
    assert first == round(FIRST_BEAT_S * rate)


def test_music_lead_in_is_never_silent_and_keeps_the_grid() -> None:
    rate = 44100
    frames = reference_frames(rate, "music")
    left = struct.unpack(f"<{len(frames) // 2}h", frames)[::2]
    # No MPEG frame (1152 samples) before the first beat is digital silence.
    frames_before = [left[i : i + 1152] for i in range(0, 2 * rate, 1152)]
    assert all(max(abs(v) for v in frame) > 20 for frame in frames_before)
    silence = struct.unpack(f"<{len(frames) // 2}h", reference_frames(rate))[::2]
    beat = round(FIRST_BEAT_S * rate)
    # Same kick at the first beat, give or take the noise bed.
    assert abs(left[beat + 5] - silence[beat + 5]) < 200
    # Kicks before it, on the same grid, down to t=0.
    earlier = round((FIRST_BEAT_S - PERIOD_S) * rate)
    assert abs(left[earlier]) > 5000
    assert abs(left[0]) > 5000


def test_fix_commands_trim_only_untagged_re_encodes(tmp_path: Path) -> None:
    source, out = tmp_path / "in.mp3", tmp_path / "out.mp3"
    trim = f"atrim=start_sample={LAME_TOTAL_DELAY}"
    assert not any(trim in a for a in fix_command("mp3-320", source, out, untagged=False))
    assert any(trim in a for a in fix_command("mp3-320", source, out, untagged=True))
    remux = fix_command("remux", source, out, untagged=True)
    assert "copy" in remux
    assert not any(trim in a for a in remux)


@pytest.mark.parametrize(
    ("first_beat", "bpm", "expected"),
    [
        (1.0, 120.0, 0.0),
        (1.026, 120.0, 26.0),
        (0.5 - 0.013, 120.0, -13.0),  # one beat earlier, 13 ms early
        (0.0, 120.0, 0.0),  # the grid extended back to 0
        (1.0, 60.0, None),  # half tempo: the analyzer missed
        (1.25, 120.0, None),  # off-beat: the analyzer missed
    ],
)
def test_shift_is_the_phase_against_the_truth(
    first_beat: float, bpm: float, expected: float | None
) -> None:
    value = shift_ms(first_beat, bpm)
    if expected is None:
        assert value is None
    else:
        assert value == pytest.approx(expected, abs=1e-6)


def test_serato_beatgrid_gives_first_position_and_bpm() -> None:
    payload = (
        b"\x01\x00"
        + struct.pack(">I", 2)
        + struct.pack(">fI", 1.0, 64)
        + struct.pack(">ff", 33.0, 120.0)
        + b"\x00"
    )
    assert parse_serato_beatgrid(payload) == pytest.approx((1.0, 120.0))


def test_rekordbox_and_traktor_readers(tmp_path: Path) -> None:
    rekordbox = tmp_path / "rekordbox.xml"
    rekordbox.write_text(
        '<DJ_PLAYLISTS><COLLECTION><TRACK Location="file://localhost/Users/x/kit/'
        'mp3-lame-cbr-44k.mp3"><TEMPO Inizio="1.026" Bpm="120.00" Metro="4/4" Battito="1"/>'
        "</TRACK></COLLECTION></DJ_PLAYLISTS>",
        encoding="utf-8",
    )
    traktor = tmp_path / "collection.nml"
    traktor.write_text(
        '<NML><COLLECTION><ENTRY><LOCATION DIR="/:kit/:" FILE="wav-44k.wav"/>'
        '<TEMPO BPM="120.000000"/><CUE_V2 NAME="AutoGrid" TYPE="4" START="1003.5"/>'
        "</ENTRY></COLLECTION></NML>",
        encoding="utf-8",
    )
    assert rekordbox_grids(rekordbox) == {"mp3-lame-cbr-44k.mp3": (1.026, 120.0)}
    assert rekordbox_grids(rekordbox, "kit") == {"mp3-lame-cbr-44k.mp3": (1.026, 120.0)}
    assert rekordbox_grids(rekordbox, "other") == {}
    assert traktor_grids(traktor) == {"wav-44k.wav": (1.0035, 120.0)}


@pytest.mark.skipif(shutil.which("lame") is None, reason="needs lame")
def test_header_variants_change_only_the_header(tmp_path: Path) -> None:
    source = tmp_path / "in.wav"
    import wave

    with wave.open(str(source), "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(44100)
        file.writeframes(bytes(4 * 44100))
    mp3 = tmp_path / "out.mp3"
    subprocess.run(["lame", "--silent", "-b", "320", str(source), str(mp3)], check=True)
    data = mp3.read_bytes()
    original = first_frame(data)
    assert case_letter(original) == "D"

    variants = header_variants(data)
    assert case_letter(first_frame(variants["ffmpeg-string"])) == "B"
    assert first_frame(variants["lame3-string"]).encoder == "LAME3.100"
    assert case_letter(first_frame(variants["lame3-string"])) == "D"
    assert first_frame(variants["bad-crc"]).crc_ok is False
    assert case_letter(first_frame(variants["no-lame-extension"])) == "grey"
    assert case_letter(first_frame(variants["no-info-frame"])) == "A"
    # Everything after the first frame is the same audio.
    tail = data[original.offset + original.size :]
    for name in ("ffmpeg-string", "lame3-string", "bad-crc", "no-lame-extension"):
        assert variants[name][original.offset + original.size :] == tail
    assert variants["no-info-frame"][original.offset :] == tail
