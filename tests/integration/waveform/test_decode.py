from pathlib import Path

import numpy as np
import pytest

from support.audio import CLIPS, FORMATS
from support.waveform import click_mp3, seconds, wav
from tunedex.timing import TimingCase, timing_case
from tunedex.waveform.decode import DecodeError, decoding

RATE = 44100
CLICK = RATE


def _decoded(path: Path) -> tuple[int, np.ndarray]:
    with decoding(path) as decoded:
        return decoded.sample_rate, np.concatenate(list(decoded.blocks))


def _first_loud(samples: np.ndarray) -> int:
    return int(np.argmax(np.abs(samples) > 0.3))


@pytest.mark.parametrize("fmt", FORMATS)
def test_every_imported_format_decodes(fmt: str) -> None:
    rate, samples = _decoded(CLIPS / f"silence.{fmt}")

    assert rate == 8000
    assert abs(len(samples) - 4000) < 1200
    assert np.abs(samples).max() < 0.01


def test_stereo_is_mixed_to_mono(tmp_path: Path) -> None:
    t = seconds(1.0)
    left, right = np.full_like(t, 0.5), np.full_like(t, -0.25)

    _, samples = _decoded(wav(tmp_path / "stereo.wav", np.stack([left, right])))

    assert samples.shape == (RATE,)
    assert np.allclose(samples, 0.125, atol=1e-4)


def test_mp3_with_a_lame_info_frame_starts_after_the_encoder_delay(tmp_path: Path) -> None:
    path = click_mp3(tmp_path / "lame.mp3", CLICK, info=True)
    found = timing_case(path)
    assert found is not None
    assert found.case is TimingCase.MP3_LAME

    _, samples = _decoded(path)

    assert abs(_first_loud(samples) - CLICK) <= 2
    assert len(samples) == 3 * RATE


def test_mp3_without_an_info_frame_keeps_the_decoders_first_sample(tmp_path: Path) -> None:
    # The file's timeline starts at the decoder's first sample: the click comes after
    # LAME's 576-sample delay and the decoder's 529, as Mixxx (offset 0) places it.
    path = click_mp3(tmp_path / "plain.mp3", CLICK, info=False)
    found = timing_case(path)
    assert found is not None
    assert found.case is TimingCase.MP3_NO_INFO

    _, samples = _decoded(path)

    assert abs(_first_loud(samples) - (CLICK + 576 + 529)) <= 2


def test_text_file_is_not_audio(tmp_path: Path) -> None:
    path = tmp_path / "notes.mp3"
    path.write_text("not audio")

    with pytest.raises(DecodeError):
        _decoded(path)


def test_missing_file_is_a_decode_error(tmp_path: Path) -> None:
    with pytest.raises(DecodeError):
        _decoded(tmp_path / "gone.flac")
