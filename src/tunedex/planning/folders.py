"""The library's music folders: planning to add and remove them."""

import os
from collections.abc import Sequence
from pathlib import Path

from tunedex.model.paths import normalize_path
from tunedex.planning.errors import InvalidArgumentError
from tunedex.planning.model import FolderChange
from tunedex.store.operations import AddLibraryFolder, RemoveLibraryFolder, SetMainLibraryFolder

FolderOperation = AddLibraryFolder | RemoveLibraryFolder | SetMainLibraryFolder


def inside(path: str, folder: str) -> bool:
    """Whether the normalized ``path`` is ``folder`` or below it."""
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def plan_folder_changes(
    current: Sequence[str],
    add: Sequence[str | os.PathLike[str]],
    remove: Sequence[str | os.PathLike[str]],
    *,
    current_main: str | None = None,
    main: str | os.PathLike[str] | None = None,
) -> tuple[tuple[FolderOperation, ...], tuple[FolderChange, ...]]:
    """Operations and changes that remove ``remove``, then add ``add``, to ``current``,
    then make ``main`` the main folder.

    A folder added must be a directory, not listed and not inside a listed folder; one
    that holds listed folders replaces them, and becomes main if one of them was. A
    folder removed must be listed, and so must the new main folder once the others are
    added.
    """
    if not add and not remove and main is None:
        raise InvalidArgumentError("give at least one folder to add or remove, or a main one")
    folders = list(current)
    operations: list[FolderOperation] = []
    changes: list[FolderChange] = []
    replaced_main: str | None = None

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
        held = [f for f in folders if inside(f, path)]
        for folder in held:
            drop(folder)
        folders.append(path)
        operations.append(AddLibraryFolder(path))
        changes.append(FolderChange("added", path))
        if current_main in held:
            replaced_main = path
    chosen = replaced_main if main is None else normalize_path(os.fspath(main))
    if chosen is None and current_main is not None and current_main not in folders and folders:
        # The store makes the first remaining folder main; the plan says so.
        changes.append(FolderChange("main", folders[0]))
    elif chosen is not None and chosen != current_main:
        if chosen not in folders:
            raise InvalidArgumentError(f"{chosen} is not a library folder: add it first")
        operations.append(SetMainLibraryFolder(chosen))
        changes.append(FolderChange("main", chosen))
    return tuple(operations), tuple(changes)
