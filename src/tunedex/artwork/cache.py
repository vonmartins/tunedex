"""A cache of covers in the home, one file per distinct image, named by its SHA-256.

A small index maps each audio file, with its size and modification time, to its image,
so a cached cover costs one ``stat``. The cache is separate from the library: reading
covers never changes the library. Deleting the folder is always safe.
"""

import contextlib
import hashlib
import os
import sqlite3
import tempfile
from dataclasses import dataclass
from pathlib import Path

from tunedex.artwork.reading import read_cover

INDEX = "index.sqlite"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS covers (
    path TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    file TEXT,
    media_type TEXT,
    width INTEGER,
    height INTEGER
)
"""


@dataclass(frozen=True, slots=True)
class CachedCover:
    """A cover in the cache: the image file, its media type and its size when known."""

    path: Path
    media_type: str
    width: int | None
    height: int | None


class ArtworkCache:
    """Covers of audio files, extracted once into ``folder``.

    One instance must be used from one thread only.
    """

    def __init__(self, folder: str | os.PathLike[str]) -> None:
        self.folder = Path(folder)
        self._connection: sqlite3.Connection | None = None

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def cover(self, audio: str | os.PathLike[str]) -> CachedCover | None:
        """The cached cover of the audio file at ``audio``, extracting it when needed.

        ``None`` when the file has no image, or cannot be read (a missing file, for one).
        The audio file is never changed.
        """
        try:
            stat = Path(audio).stat()
        except OSError:
            return None
        key = os.fspath(audio)
        connection = self._index()
        row = connection.execute(
            "SELECT file, media_type, width, height FROM covers"
            " WHERE path = ? AND size = ? AND mtime_ns = ?",
            (key, stat.st_size, stat.st_mtime_ns),
        ).fetchone()
        if row is not None:
            name, media_type, width, height = row
            if name is None:
                return None
            if (self.folder / name).is_file():
                return CachedCover(self.folder / name, media_type, width, height)
        try:
            cover = read_cover(audio)
        except OSError:
            return None
        found = None
        if cover is not None:
            name = f"{hashlib.sha256(cover.data).hexdigest()}.{cover.info.extension}"
            self._write(name, cover.data)
            info = cover.info
            found = CachedCover(self.folder / name, info.media_type, info.width, info.height)
        with connection:
            connection.execute(
                "INSERT OR REPLACE INTO covers VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    key,
                    stat.st_size,
                    stat.st_mtime_ns,
                    None if found is None else found.path.name,
                    None if found is None else found.media_type,
                    None if found is None else found.width,
                    None if found is None else found.height,
                ),
            )
        return found

    def _index(self) -> sqlite3.Connection:
        if self._connection is not None and (self.folder / INDEX).exists():
            return self._connection
        self.close()
        self.folder.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.folder / INDEX)
        connection.execute(_SCHEMA)
        self._connection = connection
        return connection

    def _write(self, name: str, data: bytes) -> None:
        target = self.folder / name
        if target.is_file():
            return
        handle, temporary = tempfile.mkstemp(dir=self.folder, prefix=".tmp-")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(data)
            Path(temporary).replace(target)
        except BaseException:
            with contextlib.suppress(OSError):
                Path(temporary).unlink()
            raise
