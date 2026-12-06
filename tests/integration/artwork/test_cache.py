import hashlib
import os
import shutil
import sys
from pathlib import Path

from support.audio import CLIPS, picture_copy
from support.images import jpeg, png
from tunedex.artwork import ArtworkCache
from tunedex.store import Store

FRONT = 3


def test_cover_is_cached_under_its_hash(tmp_path: Path) -> None:
    image = jpeg(30, 20)
    track = picture_copy(tmp_path / "music", "mp3", [(FRONT, image)])
    cache = ArtworkCache(tmp_path / "cache")

    cover = cache.cover(track)

    assert cover is not None
    assert cover.path == tmp_path / "cache" / f"{hashlib.sha256(image).hexdigest()}.jpg"
    assert cover.path.read_bytes() == image
    assert (cover.media_type, cover.width, cover.height) == ("image/jpeg", 30, 20)


def test_shared_cover_is_stored_once(tmp_path: Path) -> None:
    image = png(12, 12)
    tracks = [
        picture_copy(tmp_path / "album", "mp3", [(FRONT, image)], name=f"{n}.mp3")
        for n in range(10)
    ]
    cache = ArtworkCache(tmp_path / "cache")

    covers = {cache.cover(track) for track in tracks}

    assert len(covers) == 1
    assert [p.name for p in (tmp_path / "cache").iterdir() if p.suffix == ".png"] == [
        f"{hashlib.sha256(image).hexdigest()}.png"
    ]


def test_changed_file_gives_the_new_image(tmp_path: Path) -> None:
    track = picture_copy(tmp_path, "flac", [(FRONT, png(5, 5))])
    cache = ArtworkCache(tmp_path / "cache")
    first = cache.cover(track)
    stat = track.stat()

    picture_copy(tmp_path, "flac", [(FRONT, png(9, 9))])
    os.utime(track, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    second = cache.cover(track)

    assert first is not None and second is not None
    assert first.path != second.path
    assert (second.width, second.height) == (9, 9)


def test_cached_cover_does_not_read_the_file_again(tmp_path: Path) -> None:
    track = picture_copy(tmp_path, "mp3", [(FRONT, png(5, 5))])
    cache = ArtworkCache(tmp_path / "cache")
    first = cache.cover(track)
    stat = track.stat()
    # Same size and time but no picture: only the index can answer.
    shutil.copyfile(CLIPS / "silence.mp3", track)
    with track.open("ab") as file:
        file.write(b"\0" * (stat.st_size - track.stat().st_size))
    os.utime(track, ns=(stat.st_atime_ns, stat.st_mtime_ns))

    assert cache.cover(track) == first


def test_deleted_cache_folder_is_rebuilt(tmp_path: Path) -> None:
    track = picture_copy(tmp_path, "m4a", [(FRONT, jpeg(4, 4))])
    cache = ArtworkCache(tmp_path / "cache")
    first = cache.cover(track)
    if sys.platform == "win32":
        cache.close()  # Windows cannot delete a file that is open

    shutil.rmtree(tmp_path / "cache")
    again = cache.cover(track)

    assert again == first
    assert again is not None and again.path.is_file()


def test_track_without_picture_or_file(tmp_path: Path) -> None:
    cache = ArtworkCache(tmp_path / "cache")

    assert cache.cover(CLIPS / "silence.ogg") is None
    assert cache.cover(CLIPS / "silence.ogg") is None
    assert cache.cover(tmp_path / "missing.mp3") is None


def test_not_an_image_writes_nothing(tmp_path: Path) -> None:
    track = picture_copy(tmp_path, "mp3", [(FRONT, b"garbage")])
    cache = ArtworkCache(tmp_path / "cache")

    assert cache.cover(track) is None
    assert [p.name for p in (tmp_path / "cache").iterdir()] == ["index.sqlite"]


def test_audio_file_and_library_revision_unchanged(tmp_path: Path, store: Store) -> None:
    track = picture_copy(tmp_path, "aiff", [(FRONT, png(3, 3))])
    before = (track.read_bytes(), track.stat().st_mtime_ns, store.revision())

    ArtworkCache(tmp_path / "cache").cover(track)

    assert (track.read_bytes(), track.stat().st_mtime_ns, store.revision()) == before
