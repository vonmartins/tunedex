"""Cue and grid times on each audio file's own timeline, and each DJ app's offset from it.

Every app decodes some files with an offset of its own: an MP3's encoder delay, for
one, is removed by some apps and not by others. tunedex keeps times on the file's
timeline and converts them to and from each app's with offsets measured by the timing
kit (``scripts/timing_kit.py``).
"""

from tunedex.timing.cases import FileTiming, TimingCase, timing_case
from tunedex.timing.mp3 import Frame, first_frame

__all__ = ["FileTiming", "Frame", "TimingCase", "first_frame", "timing_case"]
