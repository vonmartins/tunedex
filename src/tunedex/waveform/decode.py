"""Decoding an audio file to mono float samples on the file's own timeline, with PyAV.

FFmpeg applies the gapless information a file carries (an MP3's LAME Info frame, an
MP4's edit list, an Opus pre-skip), as the timing module's file timeline does: an MP3
with an Info frame starts after its encoder delay, one without starts at the decoder's
first sample. Chromium, which plays files in the desktop app, decodes them the same way.
"""

import os
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import av
import av.error
import numpy as np
import numpy.typing as npt
from av.container import InputContainer

Samples = npt.NDArray[np.float32]


class DecodeError(Exception):
    """The file cannot be opened or holds no audio the decoder reads."""


@dataclass(frozen=True, slots=True)
class Decoding:
    """An open file: its sample rate and its samples, mixed to mono, block by block."""

    sample_rate: int
    blocks: Iterator[Samples]


@contextmanager
def decoding(path: str | os.PathLike[str]) -> Generator[Decoding]:
    """The audio of the file at ``path``; ``DecodeError`` when it cannot be read.

    The error can also come while the blocks are read, for a file damaged further in.
    """
    try:
        container = av.open(os.fspath(path))
    except (av.error.FFmpegError, OSError, UnicodeDecodeError) as error:
        raise DecodeError(str(error)) from error
    with container:
        if not container.streams.audio:
            raise DecodeError("no audio stream")
        stream = container.streams.audio[0]
        rate = stream.sample_rate or stream.codec_context.sample_rate
        if not rate:
            raise DecodeError("no sample rate")
        yield Decoding(rate, _blocks(container, stream))


def _blocks(container: InputContainer, stream: av.AudioStream) -> Iterator[Samples]:
    # Only the sample format changes: rate and channels stay, and channels are averaged
    # here, so a stereo file's mono mix never clips.
    resampler = av.AudioResampler(format="fltp")
    try:
        for frame in container.decode(stream):
            for converted in resampler.resample(frame):
                planes = converted.to_ndarray()
                yield planes.mean(axis=0, dtype=np.float32)
        for converted in resampler.resample(None):
            yield converted.to_ndarray().mean(axis=0, dtype=np.float32)
    except (av.error.FFmpegError, OSError) as error:
        raise DecodeError(str(error)) from error
