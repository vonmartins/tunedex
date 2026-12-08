"""Waveforms of audio files, for apps to draw: bins of range and band energy, cached.

Decoding needs the optional ``tunedex[waveforms]`` group (PyAV and numpy). This module
imports neither, so ``available()`` can be asked without them; the submodules need them.
"""

from importlib.util import find_spec

KINDS = ("overview", "detail")
OVERVIEW_BINS = 1024
DETAIL_BINS_PER_SECOND = 150
BIN_BYTES = 5
"""``min``, ``max``, ``low``, ``mid`` and ``high``, one unsigned byte each."""


def available() -> bool:
    """Whether the waveform dependencies are installed."""
    return find_spec("av") is not None and find_spec("numpy") is not None


__all__ = ["BIN_BYTES", "DETAIL_BINS_PER_SECOND", "KINDS", "OVERVIEW_BINS", "available"]
