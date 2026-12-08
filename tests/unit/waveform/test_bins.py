import numpy as np
import pytest

from tunedex.waveform import BIN_BYTES, OVERVIEW_BINS
from tunedex.waveform.bins import Waveforms, analyze

RATE = 44100


def _bins(data: bytes) -> np.ndarray:
    return np.frombuffer(data, np.uint8).reshape(-1, BIN_BYTES)


def _faded(signal: np.ndarray) -> np.ndarray:
    """``signal`` with 10 ms fades, so its ends are not clicks with energy in every band."""
    ramp = np.sin(np.linspace(0, np.pi / 2, RATE // 100)) ** 2
    faded = signal.copy()
    faded[: len(ramp)] *= ramp
    faded[-len(ramp) :] *= ramp[::-1]
    return faded


def _analyzed(samples: np.ndarray, rate: int = RATE, block: int = 1152) -> Waveforms:
    blocks = [samples[i : i + block].astype(np.float32) for i in range(0, len(samples), block)]
    made = analyze(rate, blocks)
    assert made is not None
    return made


def test_silence_has_the_middle_range_and_no_energy() -> None:
    made = _analyzed(np.zeros(10 * RATE))

    for data in (made.overview, made.detail):
        bins = _bins(data)
        assert (bins[:, 0] == 128).all()
        assert (bins[:, 1] == 128).all()
        assert (bins[:, 2:] == 0).all()


def test_full_scale_square_wave_spans_the_whole_range() -> None:
    t = np.arange(5 * RATE) / RATE
    square = np.where(np.sin(2 * np.pi * 100 * t) >= 0, 1.0, -1.0)

    for data in (_analyzed(square).overview, _analyzed(square).detail):
        bins = _bins(data)
        assert (bins[:, 0] == 0).all()
        assert (bins[:, 1] == 255).all()


def test_bands_follow_the_content() -> None:
    t = np.arange(5 * RATE) / RATE
    low, high = np.sin(2 * np.pi * 60 * t), np.sin(2 * np.pi * 8000 * t)
    signal = np.concatenate([_faded(low), _faded(high)]) * 0.5

    bins = _bins(_analyzed(signal).detail).astype(int)
    first, second = bins[30:700], bins[800:1470]

    assert (first[:, 2] > first[:, 4] + 200).all()
    assert (second[:, 4] > second[:, 2] + 200).all()
    assert (first[:, 3] < 30).all()
    assert (second[:, 3] < 30).all()


def test_mid_band_holds_a_mid_tone() -> None:
    t = np.arange(3 * RATE) / RATE
    bins = _bins(_analyzed(_faded(0.5 * np.sin(2 * np.pi * 1000 * t))).detail)

    assert (bins[30:-30, 3] >= 250).all()
    assert (bins[30:-30, 2] < 5).all()
    assert (bins[30:-30, 4] < 5).all()


def test_quiet_noise_in_an_empty_band_stays_low() -> None:
    t = np.arange(3 * RATE) / RATE
    signal = _faded(0.5 * np.sin(2 * np.pi * 60 * t) + 1e-5 * np.sin(2 * np.pi * 9000 * t))

    bins = _bins(_analyzed(signal).detail)

    assert (bins[:, 4] < 5).all()


@pytest.mark.parametrize(
    ("rate", "samples", "expected"),
    [(44100, 60 * 44100, 9000), (48000, 48000, 150), (8000, 8001, 151), (22050, 100, 1)],
)
def test_detail_has_150_bins_per_second_rounded_up(rate: int, samples: int, expected: int) -> None:
    made = _analyzed(np.zeros(samples), rate)

    assert len(made.detail) == expected * BIN_BYTES
    assert len(made.overview) == OVERVIEW_BINS * BIN_BYTES


def test_block_sizes_do_not_change_the_bins() -> None:
    signal = np.random.default_rng(1).uniform(-0.8, 0.8, 7 * RATE)

    one = _analyzed(signal, block=1152)
    other = _analyzed(signal, block=100_003)

    assert one.detail == other.detail
    assert one.overview == other.overview


def test_overview_matches_the_detail_range() -> None:
    signal = np.random.default_rng(2).uniform(-0.8, 0.8, 20 * RATE)
    made = _analyzed(signal)
    detail, overview = _bins(made.detail), _bins(made.overview)

    assert overview[:, 0].min() == detail[:, 0].min()
    assert overview[:, 1].max() == detail[:, 1].max()


def test_duration_is_the_decoded_length() -> None:
    made = _analyzed(np.zeros(44100 * 3 + 441))

    assert made.duration_us == 3_010_000
    assert made.samples == 44100 * 3 + 441


def test_no_samples_is_no_waveform() -> None:
    assert analyze(RATE, []) is None


def test_a_damaged_frame_does_not_flatten_the_track() -> None:
    # A corrupt MP3 frame can decode to values far beyond full scale.
    t = np.arange(20 * RATE) / RATE
    signal = _faded(0.5 * np.sin(2 * np.pi * 60 * t))
    signal[10 * RATE : 10 * RATE + 1152] = np.random.default_rng(3).uniform(-2e4, 2e4, 1152)

    bins = _bins(_analyzed(signal).detail)

    assert bins[:, 0].min() == 0
    assert bins[:, 1].max() == 255
    steady = np.r_[30:1450, 1560:2970]
    assert (bins[steady, 2] > 200).all()
