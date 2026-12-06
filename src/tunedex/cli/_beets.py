"""Where beets keeps its library and music, for ``import beets``."""

from tunedex.sources.beets.location import (
    beets_library,
    config_dir,
    config_settings,
    default_beets_library,
    default_music_dir,
)

__all__ = [
    "beets_library",
    "config_dir",
    "config_settings",
    "default_beets_library",
    "default_music_dir",
]
