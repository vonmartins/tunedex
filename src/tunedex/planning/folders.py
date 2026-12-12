"""The library's music folders: planning to add and remove them."""

import os
from collections.abc import Sequence
from pathlib import Path

from tunedex.model.paths import normalize_path
from tunedex.planning.errors import InvalidArgumentError
from tunedex.planning.model import FolderChange
from tunedex.store.operations import AddLibraryFolder, RemoveLibraryFolder


def inside(path: str, folder: str) -> bool:
    """Whether the normalized ``path`` is ``folder`` or below it."""
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def plan_folder_changes(
    current: Sequence[str],
    add: Sequence[str | os.PathLike[str]],
    remove: Sequence[str | os.PathLike[str]],
) -> tuple[tuple[AddLibraryFolder | RemoveLibraryFolder, ...], tuple[FolderChange, ...]]:
    """Operations and changes that remove ``remove``, then add ``add``, to ``current``.

    A folder added must be a directory, not listed and not inside a listed folder; one
    that holds listed folders replaces them. A folder removed must be listed.
    """
    if not add and not remove:
        raise InvalidArgumentError("give at least one folder to add or remove")
    folders = list(current)
    operations: list[AddLibraryFolder | RemoveLibraryFolder] = []
    changes: list[FolderChange] = []

    def drop(path: str) -> None:
        folders.remove(path)
        operations.append(RemoveLibraryFolder(path))
        changes.append(FolderChange("removed", path))

    for given in remove:
        path = normalize_path(os.fspath(given))
        if path not in folders:
            raise InvalidArgumentError(f"{path} is not a library folder")
        drop(path)
    for given in add:
        path = normalize_path(os.fspath(given))
        if not Path(path).is_dir():
            raise InvalidArgumentError(f"{path} is not a folder")
        holder = next((f for f in folders if inside(path, f)), None)
        if holder == path:
            raise InvalidArgumentError(f"{path} is already a library folder")
        if holder is not None:
            raise InvalidArgumentError(f"{path} is inside the library folder {holder}")
        for held in [f for f in folders if inside(f, path)]:
            drop(held)
        folders.append(path)
        operations.append(AddLibraryFolder(path))
        changes.append(FolderChange("added", path))
    return tuple(operations), tuple(changes)
