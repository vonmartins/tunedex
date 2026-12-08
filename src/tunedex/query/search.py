"""Search text over several fields of a track, ignoring case and accents."""

import unicodedata
from collections.abc import Callable
from pathlib import PurePath

from tunedex.model.track import Track

# Letters that are not a base letter plus marks, so NFKD leaves them as they are.
_PLAIN = str.maketrans(
    {"ø": "o", "æ": "ae", "œ": "oe", "ł": "l", "đ": "d", "þ": "th", "\u0131": "i"}
)

SEARCHED_FIELDS = ("title", "artist", "album", "remixer", "label", "comment")


def fold(text: str) -> str:
    """``text`` without case or accents, so ``Rødhåd`` and ``rodhad`` compare equal."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    bare = "".join(c for c in decomposed if not unicodedata.combining(c))
    return bare.translate(_PLAIN)


def matcher(text: str) -> Callable[[Track], bool] | None:
    """A test that keeps tracks holding every word of ``text``; ``None`` if it has none.

    Each word must appear, as part of a word or whole, in the title, artist, album,
    remixer, label, comment or file name.
    """
    words = fold(text).split()
    if not words:
        return None

    def matches(track: Track) -> bool:
        haystack = _haystack(track)
        return all(word in haystack for word in words)

    return matches


def _haystack(track: Track) -> str:
    values = [getattr(track, name) or "" for name in SEARCHED_FIELDS]
    values.append(PurePath(track.path_origin).name)
    return fold("\n".join(values))
