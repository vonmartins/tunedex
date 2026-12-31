"""A cache of waveforms in the home, one entry per audio file version.

An entry is named by the SHA-256 of the file's path, size and modification time and the
format version: ``<key>.overview`` and ``<key>.detail`` hold the bins, and ``<key>.json``,
written last, the decoded duration. Both kinds are made by one decode. Entries of a file
that changed are never read again. Deleting the folder is always safe; the audio file is
never changed.
"""

import contextlib
import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from tunedex.waveform import BIN_BYTES, DETAIL_BINS_PER_SECOND, KINDS
from tunedex.waveform.bins import Waveforms, analyze
from tunedex.waveform.decode import DecodeError, decoding

FORMAT_VERSION = 2
"""Changes when the bins are computed differently, so older entries are not used."""


@dataclass(frozen=True, slots=True)
class CachedWaveform:
    """A waveform file in the cache, its number of bins and the track's decoded length."""

    path: Path
    bins: int
    bins_per_second: int | None
    duration_us: int


class WaveformCache:
    """Waveforms of audio files, made once into ``folder``. Safe from any thread."""

    def __init__(self, folder: str | os.PathLike[str]) -> None:
        self.folder = Path(folder)

    def waveform(self, audio: str | os.PathLike[str], kind: str) -> CachedWaveform | None:
        """The ``kind`` waveform of the file at ``audio``, decoding it when needed.

        ``None`` when the file is missing or its audio cannot be decoded.
        """
        if kind not in KINDS:
            raise ValueError(f"no waveform kind {kind}")
        try:
            stat = Path(audio).stat()
        except OSError:
            return None
        key = _key(os.fspath(audio), stat.st_size, stat.st_mtime_ns)
        duration_us = self._duration(key)
        if duration_us is None or not (self.folder / f"{key}.{kind}").is_file():
            made = _make(audio)
            if made is None:
                return None
            self._store(key, made)
            duration_us = made.duration_us
        path = self.folder / f"{key}.{kind}"
        bins = path.stat().st_size // BIN_BYTES
        per_second = DETAIL_BINS_PER_SECOND if kind == "detail" else None
        return CachedWaveform(path, bins, per_second, duration_us)

    def cached(self, audio: str | os.PathLike[str], kind: str) -> bool:
        """Whether the ``kind`` waveform of the file at ``audio`` is cached as it is now."""
        try:
            stat = Path(audio).stat()
        except OSError:
            return False
        key = _key(os.fspath(audio), stat.st_size, stat.st_mtime_ns)
        return self._duration(key) is not None and (self.folder / f"{key}.{kind}").is_file()

    def _duration(self, key: str) -> int | None:
        try:
            data = json.loads((self.folder / f"{key}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        duration = cast("dict[str, object]", data).get("duration_us")
        return duration if isinstance(duration, int) else None

    def _store(self, key: str, made: Waveforms) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self._write(f"{key}.overview", made.overview)
        self._write(f"{key}.detail", made.detail)
        self._write(f"{key}.json", json.dumps({"duration_us": made.duration_us}).encode())

    def _write(self, name: str, data: bytes) -> None:
        handle, temporary = tempfile.mkstemp(dir=self.folder, prefix=".tmp-")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(data)
            Path(temporary).replace(self.folder / name)
        except BaseException:
            with contextlib.suppress(OSError):
                Path(temporary).unlink()
            raise


def _key(path: str, size: int, mtime_ns: int) -> str:
    text = json.dumps([path, size, mtime_ns, FORMAT_VERSION])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make(audio: str | os.PathLike[str]) -> Waveforms | None:
    try:
        with decoding(audio) as decoded:
            return analyze(decoded.sample_rate, decoded.blocks)
    except DecodeError:
        return None
