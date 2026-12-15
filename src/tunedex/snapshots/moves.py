"""Moving files without ever overwriting or losing one.

A move on one file system is a rename; a case-only change goes through a temporary name.
A move to another file system is a copy, checked against the original before the
original is removed.
"""

import contextlib
import errno
import hashlib
import os
import secrets
import shutil
from pathlib import Path

_CHUNK = 1 << 20


def case_only(old: Path, new: Path) -> bool:
    """Whether ``new`` is ``old`` with only the case of its name changed."""
    # Strings, not paths: Windows paths compare equal ignoring case.
    return (
        old.name != new.name
        and os.fspath(old.parent) == os.fspath(new.parent)
        and old.name.casefold() == new.name.casefold()
    )


def name_free(old: Path, new: Path) -> bool:
    """Whether ``old`` can take the name ``new`` without replacing another file.

    On file systems that ignore case, a case-only change finds ``old`` itself at ``new``.
    """
    if not os.path.lexists(new):
        return True
    return case_only(old, new) and old.samefile(new)


def move_file(old: Path, new: Path) -> tuple[Path, ...]:
    """Move ``old`` to ``new``, creating the folders ``new`` needs; those folders.

    Nothing is overwritten. When the move fails, ``old`` is where it was and the folders
    created for it are removed again.
    """
    if not name_free(old, new):
        raise FileExistsError(f"{new} already exists")
    created = make_folders(new.parent)
    try:
        if case_only(old, new):
            temporary = _temporary(old)
            old.rename(temporary)
            try:
                temporary.rename(new)
            except OSError:
                temporary.rename(old)
                raise
        else:
            _move(old, new)
    except BaseException:
        remove_empty(created)
        raise
    return created


def make_folders(folder: Path) -> tuple[Path, ...]:
    """Create ``folder`` and the parents it needs; the folders created, outermost first."""
    missing: list[Path] = []
    for candidate in (folder, *folder.parents):
        if candidate.is_dir():
            break
        missing.append(candidate)
    created: list[Path] = []
    try:
        for candidate in reversed(missing):
            candidate.mkdir()
            created.append(candidate)
    except BaseException:
        remove_empty(created)
        raise
    return tuple(created)


def remove_empty(folders: tuple[Path, ...] | list[Path]) -> None:
    """Remove each of ``folders`` that is empty, innermost first; never one with files."""
    for folder in sorted(folders, key=lambda f: len(f.parts), reverse=True):
        with contextlib.suppress(OSError):
            folder.rmdir()


def _temporary(path: Path) -> Path:
    return path.with_name(f".{path.name}.tunedex-{secrets.token_hex(4)}.tmp")


def _rename(old: Path, new: Path) -> None:
    old.rename(new)  # looked up when called, so tests can simulate another drive


def _copy(old: Path, new: Path) -> None:
    shutil.copy2(old, new)  # looked up when called, so tests can make it fail


def _move(old: Path, new: Path) -> None:
    try:
        _rename(old, new)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        _move_across(old, new)


def _move_across(old: Path, new: Path) -> None:
    """Copy ``old`` next to ``new``, check the copy, give it its name, remove ``old``."""
    temporary = _temporary(new)
    try:
        _copy(old, temporary)
        with temporary.open("rb+") as copied:
            os.fsync(copied.fileno())
        if old.stat().st_size != temporary.stat().st_size or _sha256(old) != _sha256(temporary):
            raise OSError(errno.EIO, f"the copy of {old} differs from it", os.fspath(new))
        if not name_free(old, new):
            raise FileExistsError(f"{new} already exists")
        temporary.rename(new)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    try:
        old.unlink()
    except BaseException:
        new.unlink(missing_ok=True)  # the original stays where it was
        raise


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
