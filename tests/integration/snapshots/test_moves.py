"""Moving files: folders created, and moves to another drive (specs/file-organizing)."""

import errno
import os
import shutil
from pathlib import Path

import pytest

from tunedex.snapshots import moves
from tunedex.snapshots.moves import move_file


def other_drive(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every rename across folders fails as it does between file systems."""
    real = os.rename

    def rename(old: Path, new: Path) -> None:
        if Path(old).parent != Path(new).parent:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        real(old, new)

    monkeypatch.setattr(moves, "_rename", rename)


def test_folders_created(tmp_path: Path) -> None:
    old = tmp_path / "dl" / "a.mp3"
    old.parent.mkdir()
    old.write_bytes(b"audio")

    created = move_file(old, tmp_path / "Techno" / "Artist" / "a.mp3")

    assert created == (tmp_path / "Techno", tmp_path / "Techno" / "Artist")
    assert (tmp_path / "Techno" / "Artist" / "a.mp3").read_bytes() == b"audio"
    assert not old.exists()


def test_other_drive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    other_drive(monkeypatch)
    old = tmp_path / "usb" / "old" / "a.mp3"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"audio" * 1000)
    new = tmp_path / "music" / "Techno" / "a.mp3"

    move_file(old, new)

    assert new.read_bytes() == b"audio" * 1000
    assert not old.exists()
    assert sorted(p.name for p in new.parent.iterdir()) == ["a.mp3"]


def test_copy_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    other_drive(monkeypatch)

    def full(old: Path, new: Path) -> None:
        Path(new).write_bytes(Path(old).read_bytes()[:3])
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(moves, "_copy", full)
    old = tmp_path / "usb" / "a.mp3"
    old.parent.mkdir()
    old.write_bytes(b"audio")

    with pytest.raises(OSError, match="No space left"):
        move_file(old, tmp_path / "music" / "Techno" / "a.mp3")

    assert old.read_bytes() == b"audio"
    assert not (tmp_path / "music").exists()


def test_bad_copy_is_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    other_drive(monkeypatch)

    def corrupt(old: Path, new: Path) -> None:
        shutil.copyfile(old, new)
        with Path(new).open("r+b") as file:
            file.write(b"X")

    monkeypatch.setattr(moves, "_copy", corrupt)
    old = tmp_path / "usb" / "a.mp3"
    old.parent.mkdir()
    old.write_bytes(b"audio")

    with pytest.raises(OSError, match="differs"):
        move_file(old, tmp_path / "music" / "a.mp3")

    assert old.read_bytes() == b"audio"
    assert not (tmp_path / "music").exists()


def test_never_overwrites(tmp_path: Path) -> None:
    old, taken = tmp_path / "a.mp3", tmp_path / "x" / "b.mp3"
    old.write_bytes(b"a")
    taken.parent.mkdir()
    taken.write_bytes(b"b")

    with pytest.raises(FileExistsError):
        move_file(old, taken)

    assert taken.read_bytes() == b"b"
