"""Reducing decoded samples to waveform bins: the range and three band energies.

The audio is split into bands in the frequency domain, segment by segment. Each segment
is transformed with a margin of samples on both sides (silence before the track's start
and after its end), tapered to zero at its outer ends so the transform sees no jump
where it wraps around. The spectrum is split by two smooth crossovers, around 250 Hz and
4 kHz, whose impulse responses are short; the three bands add up to the signal. Only the
middle of each segment is kept. Each detail bin then takes the lowest and highest sample
and the energy of each band. Overview bins are made from runs of detail bins, so one
pass gives both.
"""

# numpy 2.5's stubs, read for the Python 3.11 that pyright checks against, leave part of
# their array-like parameter types unknown; the results used here are fully typed.
# pyright: reportUnknownMemberType=false

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from tunedex.waveform import DETAIL_BINS_PER_SECOND, OVERVIEW_BINS
from tunedex.waveform.decode import Samples

LOW_HZ = (200.0, 300.0)
HIGH_HZ = (3500.0, 4500.0)
"""Where each crossover starts and ends: a raised cosine between the two frequencies."""
TRANSFORM_SIZE = 1 << 17
"""Samples per transform: a segment and its margins, padded to a size fast to transform."""
MARGIN = 4096
"""Samples transformed on each side of a segment and then dropped."""
LOUD_PERCENTILE = 99.5
"""Each band is scaled so this share of its bins stays below full height; the rest
clip, so a few loud bursts do not flatten the whole track."""
FLOOR_RMS = 10 ** (-60 / 20)
"""A band never quieter than -60 dBFS is not scaled up to full height."""

Floats = npt.NDArray[np.float64]
Ints = npt.NDArray[np.int64]


@dataclass(frozen=True, slots=True)
class Waveforms:
    """Both kinds of a track's waveform, as bytes of five per bin."""

    overview: bytes
    detail: bytes
    samples: int
    sample_rate: int

    @property
    def duration_us(self) -> int:
        return (self.samples * 1_000_000 + self.sample_rate // 2) // self.sample_rate


def analyze(sample_rate: int, blocks: Iterable[Samples]) -> Waveforms | None:
    """The waveforms of ``blocks``, mono samples at ``sample_rate``; ``None`` when empty."""
    analyzer = _Analyzer(sample_rate)
    for block in blocks:
        analyzer.feed(block)
    return analyzer.finish()


@dataclass
class _Bins:
    """Detail bins analyzed so far: range, band energy sums and sample counts."""

    mins: list[Samples]
    maxs: list[Samples]
    energy: list[Floats]
    counts: list[Ints]


class _Analyzer:
    def __init__(self, sample_rate: int) -> None:
        self.rate = sample_rate
        self._buffer: Samples = np.empty(0, np.float32)
        self._start = 0
        """The position of the buffer's first sample in the track."""
        self._pending: list[Samples] = []
        self._total = 0
        self._next_bin = 0
        self._bins = _Bins([], [], [], [])
        # As many detail bins as fit in a transform with the margins, whatever their sizes.
        span = TRANSFORM_SIZE - 2 * MARGIN - sample_rate // DETAIL_BINS_PER_SECOND - 1
        self._segment_bins = max(1, span * DETAIL_BINS_PER_SECOND // sample_rate)
        self._gains = _gains(sample_rate)

    def _edge(self, index: int) -> int:
        return index * self.rate // DETAIL_BINS_PER_SECOND

    def feed(self, block: Samples) -> None:
        # A damaged frame can decode far outside the full scale; players clip it.
        self._pending.append(np.clip(block, -1.0, 1.0))
        self._total += len(block)
        if self._edge(self._next_bin + self._segment_bins) + MARGIN > self._total:
            return
        self._take_pending()
        while self._edge(self._next_bin + self._segment_bins) + MARGIN <= self._total:
            self._analyze(self._next_bin + self._segment_bins)

    def finish(self) -> Waveforms | None:
        if self._total == 0:
            return None
        self._take_pending()
        count = -(-self._total * DETAIL_BINS_PER_SECOND // self.rate)
        while self._next_bin < count:
            self._analyze(min(self._next_bin + self._segment_bins, count))
        bins = self._bins
        mins, maxs = np.concatenate(bins.mins), np.concatenate(bins.maxs)
        energy, counts = np.concatenate(bins.energy, axis=1), np.concatenate(bins.counts)
        starts = np.arange(OVERVIEW_BINS, dtype=np.int64) * count // OVERVIEW_BINS
        overview = _encode(
            np.minimum.reduceat(mins, starts),
            np.maximum.reduceat(maxs, starts),
            np.add.reduceat(energy, starts, axis=1),
            np.add.reduceat(counts, starts),
        )
        detail = _encode(mins, maxs, energy, counts)
        return Waveforms(overview, detail, self._total, self.rate)

    def _take_pending(self) -> None:
        if self._pending:
            self._buffer = np.concatenate([self._buffer, *self._pending])
            self._pending = []

    def _analyze(self, end_bin: int) -> None:
        """Analyze the detail bins from the next one up to ``end_bin``, not included."""
        first = self._edge(self._next_bin)
        last = min(self._edge(end_bin), self._total)
        low = max(first - MARGIN, self._start)
        high = min(last + MARGIN, self._total)
        window = self._buffer[low - self._start : high - self._start]
        samples = window[first - low : last - low]
        # At the track's ends the margin is silence.
        before, after = MARGIN - (first - low), MARGIN - (high - last)
        padded = np.pad(window, (before, after)) * _taper(len(window) + before + after)
        bands = _bands(padded, self._gains)[:, MARGIN : MARGIN + last - first]
        edges = np.arange(self._next_bin, end_bin, dtype=np.int64) * self.rate
        starts = edges // DETAIL_BINS_PER_SECOND - first
        bins = self._bins
        bins.mins.append(np.minimum.reduceat(samples, starts))
        bins.maxs.append(np.maximum.reduceat(samples, starts))
        bins.energy.append(np.add.reduceat(bands * bands, starts, axis=1))
        bins.counts.append(np.diff(np.append(starts, last - first)))
        self._next_bin = end_bin
        keep = max(self._edge(end_bin) - MARGIN, self._start)
        self._buffer = self._buffer[keep - self._start :]
        self._start = keep


_RAMP = np.sin(np.linspace(0.0, np.pi / 2, MARGIN, endpoint=False)) ** 2


def _taper(length: int) -> Floats:
    """Ones, with half a Hann window over each margin."""
    return np.concatenate([_RAMP, np.ones(length - 2 * MARGIN), _RAMP[::-1]])


def _crossover(frequencies: Floats, edges: tuple[float, float]) -> Floats:
    """0 below the first edge, 1 above the second, a raised cosine between."""
    position = np.clip((frequencies - edges[0]) / (edges[1] - edges[0]), 0.0, 1.0)
    return np.sin(position * np.pi / 2) ** 2


def _gains(rate: int) -> Floats:
    """The low and high bands' gains over a transform's frequencies."""
    frequencies = np.fft.rfftfreq(TRANSFORM_SIZE, 1 / rate).astype(np.float64)
    return np.stack([1.0 - _crossover(frequencies, LOW_HZ), _crossover(frequencies, HIGH_HZ)])


def _bands(window: Floats, gains: Floats) -> Floats:
    """``window`` split into three signals: below 250 Hz, up to 4 kHz and above.

    The window ends at zero, so padding it to the transform's size adds no jump. The
    bands add up to the window, so the middle one is what the other two leave.
    """
    spectrum = np.fft.rfft(window, n=TRANSFORM_SIZE)
    low, high = (np.fft.irfft(spectrum * gain, n=TRANSFORM_SIZE)[: len(window)] for gain in gains)
    return np.stack([low, window - low - high, high])


def _encode(mins: Samples, maxs: Samples, energy: Floats, counts: Ints) -> bytes:
    """Five bytes per bin: the range mapped to 0-255, then each band's RMS scaled."""
    rms = np.sqrt(energy / counts)
    loud = np.percentile(rms, LOUD_PERCENTILE, axis=1, keepdims=True)
    loud = np.maximum(loud, FLOOR_RMS)
    columns = [
        np.rint((np.clip(mins, -1.0, 1.0) + 1.0) * 127.5),
        np.rint((np.clip(maxs, -1.0, 1.0) + 1.0) * 127.5),
        *np.rint(np.minimum(rms / loud, 1.0) * 255.0),
    ]
    return np.stack(columns, axis=1).astype(np.uint8).tobytes()
