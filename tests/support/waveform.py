"""Audio written for waveform tests: WAV files from samples and MP3s with a click.

Needs the ``tunedex[waveforms]`` group; ``tests/conftest.py`` skips the tests using this
module without it.
"""

import struct
import wave
from pathlib import Path

import av
import numpy as np
import numpy.typing as npt

from tunedex.timing.mp3 import crc16, first_frame

Signal = npt.NDArray[np.float64]


def wav(path: Path, samples: Signal, rate: int = 44100) -> Path:
    """A 16-bit WAV file of ``samples``, -1.0 to 1.0, mono or ``(channels, n)``."""
    channels = 1 if samples.ndim == 1 else samples.shape[0]
    frames = np.rint(np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
    if channels > 1:
        frames = frames.T
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(frames.tobytes())
    return path


def seconds(duration: float, rate: int = 44100) -> Signal:
    """The times of ``duration`` seconds of samples."""
    return np.arange(round(duration * rate)) / rate


def click_mp3(path: Path, position: int, *, info: bool, rate: int = 44100) -> Path:
    """A 3-second mono MP3 encoded by LAME, silent but for a click at sample ``position``.

    With ``info`` the first frame is a LAME Info frame, which FFmpeg writes with its own
    encoder name; the name is made LAME's, with its checksum, as LAME itself writes it.
    """
    signal = np.zeros(3 * rate, np.float32)
    signal[position : position + 20] = 0.9
    options = {} if info else {"write_xing": "0"}
    with av.open(str(path), "w", format="mp3", options=options) as out:
        stream = out.add_stream("libmp3lame", rate=rate, layout="mono")
        frame = av.AudioFrame.from_ndarray(signal[None, :], format="fltp", layout="mono")
        frame.sample_rate = rate
        for packet in [*stream.encode(frame), *stream.encode(None)]:
            out.mux(packet)
    if info:
        _name_lame(path)
    return path


def _name_lame(path: Path) -> None:
    data = bytearray(path.read_bytes())
    frame = first_frame(bytes(data))
    assert frame.lame_offset is not None
    start = frame.offset
    lame = start + frame.lame_offset
    data[lame : lame + 9] = b"LAME3.100"
    data[lame + 34 : lame + 36] = struct.pack(">H", crc16(bytes(data[start : lame + 34])))
    path.write_bytes(bytes(data))
