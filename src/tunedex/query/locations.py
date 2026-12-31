"""Where the apps' libraries are when no location is given, and whether they are there."""

import os
from dataclasses import dataclass
from pathlib import Path

from tunedex.adapters.mixxx import MixxxAdapter
from tunedex.adapters.mixxx.location import default_mixxx_location
from tunedex.adapters.mixxx.reader import database_path
from tunedex.model.paths import normalize_path
from tunedex.sources.beets import BeetsSource
from tunedex.sources.beets.location import default_beets_library


@dataclass(frozen=True, slots=True)
class AppLocation:
    """Where plans of the app ``name`` read (``read``) and write (``written``) by default."""

    name: str
    read: str | None
    written: str | None
    found: bool


def app_locations() -> list[AppLocation]:
    """The default places of Mixxx, Rekordbox, beets and M3U, and which are found.

    Only default paths are looked at; nothing is read from the network.
    """
    mixxx = database_path(default_mixxx_location())
    beets = default_beets_library()
    return [
        _location("mixxx", mixxx, mixxx, found=MixxxAdapter().detect(mixxx).matches),
        _location("rekordbox", None, None, found=False),
        _location("beets", beets, None, found=BeetsSource().detect(beets).matches),
        _location("m3u", None, None, found=False),
    ]


def _location(name: str, read: Path | None, written: Path | None, *, found: bool) -> AppLocation:
    def shown(path: Path | None) -> str | None:
        return None if path is None else normalize_path(os.fspath(path.absolute()))

    return AppLocation(name, shown(read), shown(written), found)
