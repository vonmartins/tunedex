"""Planning to organize the tracks' files: one destination folder, paths from a pattern.

Every selected track's file moves under the destination, wherever it is now. The skip
rules are those of renames: nothing is overwritten.
"""

import os
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

from tunedex.model.ids import TrackId
from tunedex.model.paths import normalize_path
from tunedex.model.track import Track
from tunedex.planning.errors import InvalidArgumentError, PlanError
from tunedex.planning.folders import inside
from tunedex.planning.model import TrashFile
from tunedex.planning.renames import MOVED, RenamePlan, plan_moves
from tunedex.renaming import (
    DEFAULT_PATH_PATTERN,
    DEFAULT_UNSORTED,
    Missing,
    PathPattern,
    PatternError,
    parse_path_pattern,
    unsorted_problem,
)
from tunedex.rules import ruleset as rulesets
from tunedex.sources.folder_scan import AUDIO_EXTENSIONS
from tunedex.store import Store


def destination_folder(store: Store, to: str | os.PathLike[str] | None) -> tuple[Path, list[str]]:
    """Where the files go: ``to``, else the main library folder; and warnings about it."""
    if to is None:
        main = store.main_library_folder()
        if main is None:
            raise InvalidArgumentError(
                "the library has no library folders: add one (tunedex folders add), or name"
                " a destination"
            )
        return Path(main), []
    folder = Path(to)
    normalized = normalize_path(os.fspath(folder))
    if not any(inside(normalized, f) for f in store.library_folders()):
        return folder, [
            f"{folder} is not in a library folder: a scan with no folder does not look there"
        ]
    return folder, []


def plan_organize_moves(
    store: Store,
    pattern: PathPattern,
    tracks: Iterable[Track],
    destination: Path,
    *,
    unsorted: str = DEFAULT_UNSORTED,
) -> RenamePlan:
    """The moves of the ``tracks``' files to ``destination`` / the paths ``pattern`` gives.

    A track the pattern cannot name goes to ``destination`` / ``unsorted`` under its
    current file name, or is skipped when ``unsorted`` is empty.
    """
    lacking: dict[TrackId, str] = {}

    def where(track: Track, old: Path) -> Path | str:
        names = pattern.format(track, old.suffix)
        if isinstance(names, Missing):
            why, lack = f"it has no {names.field}", f"no {names.field}"
        elif names is None:
            why, lack = "the pattern gives it an empty folder or file name", "an empty name"
        else:
            return destination.joinpath(*names)
        if not unsorted:
            return why
        lacking[track.id] = lack
        return destination / unsorted / old.name

    moved = plan_moves(store, tracks, where, MOVED)
    moved_ids = {c.track_id for c in moved.changes}
    counts = Counter(lack for track_id, lack in lacking.items() if track_id in moved_ids)
    warnings = [
        f"1 track with {lack} goes to {unsorted}"
        if count == 1
        else f"{count} tracks with {lack} go to {unsorted}"
        for lack, count in sorted(counts.items())
    ]
    return replace(moved, warnings=(*warnings, *moved.warnings))


# Cleaning: everything in the library folders that is neither audio nor a playlist.

KEPT_EXTENSIONS = frozenset(
    {
        # Audio: what a scan reads, and other formats a DJ may keep, so that a format
        # tunedex cannot read is never trashed.
        *AUDIO_EXTENSIONS,
        ".wma", ".opus", ".aac", ".alac", ".ape", ".wv", ".dsf", ".dff", ".mp2", ".mpc",
        ".oga", ".mka", ".caf", ".tta",
        # Playlists, and cue sheets, which belong to their audio.
        ".m3u", ".m3u8", ".pls", ".xspf", ".cue",
    }
)  # fmt: skip


def clean_roots(store: Store, under: str | os.PathLike[str] | None) -> list[Path]:
    """The folders a clean looks in: the library folders found, or the part of them
    ``under`` names."""
    folders = [f for f in store.library_folders() if Path(f).is_dir()]
    if under is None:
        return [Path(f) for f in folders]
    chosen = normalize_path(os.fspath(under))
    if any(inside(chosen, f) for f in folders):
        return [Path(under)]
    return [Path(f) for f in folders if inside(f, chosen)]


def files_to_clean(roots: Iterable[Path], *, skip: Iterable[Path] = ()) -> list[TrashFile]:
    """The files below ``roots`` that are neither audio nor playlists, by path.

    Symbolic links, hidden folders and the folders in ``skip`` (the tunedex home) are
    left alone.
    """
    skipped = {normalize_path(os.fspath(p)) for p in skip}
    found: dict[str, TrashFile] = {}
    pending = list(roots)
    while pending:
        folder = pending.pop()
        if normalize_path(os.fspath(folder)) in skipped:
            continue
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if not entry.name.startswith("."):
                    pending.append(Path(entry.path))
            elif entry.is_file() and Path(entry.name).suffix.lower() not in KEPT_EXTENSIONS:
                stat = entry.stat()
                found[entry.path] = TrashFile(entry.path, stat.st_size, stat.st_mtime_ns)
    return [found[path] for path in sorted(found)]


def chosen_unsorted(text: str | None, rules_file: Path) -> str:
    """``text``, else the rules file's organize unsorted folder, else the default."""
    if text is not None:
        if problem := unsorted_problem(text):
            raise PlanError(problem)
        return text
    configured = rulesets.load(rules_file).unsorted if rules_file.exists() else None
    return DEFAULT_UNSORTED if configured is None else configured


def chosen_pattern(text: str | None, rules_file: Path) -> PathPattern:
    """``text``, else the rules file's organize pattern, else the default."""
    try:
        if text is not None:
            return parse_path_pattern(text)
    except PatternError as error:
        raise PlanError(str(error)) from None
    configured = rulesets.load(rules_file).organize if rules_file.exists() else None
    return configured or parse_path_pattern(DEFAULT_PATH_PATTERN)
