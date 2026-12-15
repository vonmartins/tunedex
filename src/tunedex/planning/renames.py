"""Planning renames of the tracks' files from a pattern of fields, inside their folders.

Nothing is ever overwritten: a name already taken, or one two tracks would share, is
skipped with a warning. Names are compared ignoring case and Unicode normalization, as
macOS and Windows do.
"""

import os
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from tunedex.adapters.losses import display_name
from tunedex.model.ids import TrackId
from tunedex.model.paths import normalize_path
from tunedex.model.track import Track
from tunedex.planning.model import FileRename, TrackChange
from tunedex.renaming import Missing, Pattern, safe_name
from tunedex.store import Store

_APPS = {"mixxx": "the Mixxx database", "m3u": "the M3U playlists", "beets": "the beets library"}


@dataclass(frozen=True, slots=True, kw_only=True)
class RenamePlan:
    renames: tuple[FileRename, ...]
    changes: tuple[TrackChange, ...]
    warnings: tuple[str, ...]


def _fold(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


@dataclass(frozen=True, slots=True)
class _Candidate:
    track: Track
    old: Path
    new: Path


def plan_renames(store: Store, pattern: Pattern, listed: Iterable[Track]) -> RenamePlan:
    """The renames ``pattern`` gives the files of the ``listed`` tracks, in their folders."""

    def destination(track: Track, old: Path) -> Path | str:
        stem = pattern.format(track)
        if isinstance(stem, Missing):
            return f"it has no {stem.field}"
        name = safe_name(stem, old.suffix)
        if name is None:
            return "the pattern gives it an empty name"
        return old.with_name(name)

    return plan_moves(store, listed, destination, RENAMED)


@dataclass(frozen=True, slots=True)
class Words:
    """How warnings name what happens to the files."""

    done: str
    """``renamed`` or ``moved``."""
    old: str
    """``names`` or ``paths``."""


RENAMED = Words("renamed", "names")
MOVED = Words("moved", "paths")
Destination = Callable[[Track, Path], Path | str]
"""The new path of a track's file, or why it is skipped."""


def plan_moves(
    store: Store, listed: Iterable[Track], destination: Destination, words: Words
) -> RenamePlan:
    """Moves of the ``listed`` tracks' files to where ``destination`` says.

    Missing files, taken paths and paths two tracks would share are skipped with a
    warning; a path held by a file that itself moves counts as taken.
    """
    warnings: list[str] = []
    candidates: list[_Candidate] = []
    for track in sorted(listed, key=lambda t: t.path):
        old = Path(track.path_origin)
        state = store.file_state(track.id)
        if (state is not None and state.missing) or not old.is_file():
            warnings.append(f"{old}: not {words.done}, the file is missing")
            continue
        new = destination(track, old)
        if isinstance(new, str):
            warnings.append(f"{old}: not {words.done}, {new}")
            continue
        if _same(old, new):
            continue
        candidates.append(_Candidate(track, old, new))

    chosen = _without_collisions(candidates, warnings, words)
    renames = tuple(FileRename(c.track.id, os.fspath(c.old), os.fspath(c.new)) for c in chosen)
    changes = tuple(
        TrackChange(
            change="moved",
            track_id=c.track.id,
            path=normalize_path(os.fspath(c.new)),
            name=display_name(c.track),
            old_path=c.track.path,
        )
        for c in chosen
    )
    warnings.extend(_other_apps(store.linked_targets(), [c.track.id for c in chosen], words))
    return RenamePlan(renames=renames, changes=changes, warnings=tuple(warnings))


def _same(old: Path, new: Path) -> bool:
    """Whether ``new`` is ``old``, up to the Unicode form of its parts."""
    return unicodedata.normalize("NFC", os.fspath(old)) == unicodedata.normalize(
        "NFC", os.fspath(new)
    )


def _without_collisions(
    candidates: list[_Candidate], warnings: list[str], words: Words
) -> list[_Candidate]:
    by_target: defaultdict[tuple[Path, str], list[_Candidate]] = defaultdict(list)
    for candidate in candidates:
        by_target[candidate.new.parent, _fold(candidate.new.name)].append(candidate)
    listings: dict[Path, defaultdict[str, list[str]]] = {}
    chosen: list[_Candidate] = []
    for (folder, folded), group in by_target.items():
        if len(group) > 1:
            names = ", ".join(str(c.old) for c in group)
            target = (
                f"named {group[0].new.name}"
                if words is RENAMED
                else f"moved to {os.fspath(group[0].new)}"
            )
            warnings.append(f"{names} would all be {target}; none of them is {words.done}")
            continue
        (candidate,) = group
        if folder not in listings:
            listings[folder] = defaultdict(list)
            for entry in _listing(folder):
                listings[folder][_fold(entry)].append(entry)
        # In its own folder, a file only changing the case of its name is not in its way.
        own = unicodedata.normalize("NFC", candidate.old.name)
        in_place = _same(candidate.old.parent, folder)
        taken = [
            n
            for n in listings[folder][folded]
            if not in_place or unicodedata.normalize("NFC", n) != own
        ]
        if taken:
            warnings.append(
                f"{candidate.old}: not {words.done}, {folder / taken[0]} already has that name"
            )
            continue
        chosen.append(candidate)
    return sorted(chosen, key=lambda c: c.track.path)


def _listing(folder: Path) -> list[str]:
    try:
        return [entry.name for entry in folder.iterdir()]
    except OSError:
        return []


def _other_apps(
    linked: Mapping[TrackId, set[str]], renamed: list[TrackId], words: Words
) -> list[str]:
    counts: defaultdict[str, int] = defaultdict(int)
    for track_id in renamed:
        for target in linked.get(track_id, ()):
            counts[target] += 1
    warnings: list[str] = []
    for target, count in sorted(counts.items()):
        app = _APPS.get(target.split("-", 1)[0], "the app")
        tracks = "track" if count == 1 else "tracks"
        warnings.append(
            f"{app} {target} still refers to the old {words.old} of {count} {words.done}"
            f" {tracks}; it will not find them there"
        )
    return warnings
