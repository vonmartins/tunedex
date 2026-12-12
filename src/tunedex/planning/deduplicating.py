"""Reporting duplicate tracks, and planning their merge into the track kept from each group."""

import os
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypeAlias

from tunedex.adapters.losses import display_name
from tunedex.duplicates.grouping import find_groups
from tunedex.duplicates.merging import merge
from tunedex.duplicates.ranking import Facts, rank
from tunedex.model.ids import TrackId
from tunedex.model.paths import normalize_path
from tunedex.model.playlist import held
from tunedex.model.track import Track
from tunedex.planning.diff import diff_tracks
from tunedex.planning.model import FieldChange, TrackChange, TrashFile
from tunedex.planning.relocating import report
from tunedex.store import Store
from tunedex.store.operations import IgnoreDuplicates, LibraryOperation, MergeTracks

GroupKey: TypeAlias = frozenset[TrackId]
Decision: TypeAlias = TrackId | Literal["skip", "ignore"]
"""The track to keep from a group, or leaving it unmerged, or marking it as not duplicates."""

# The apps whose own libraries list a file tunedex may trash.
_APPS = {"beets": "beets", "mixxx": "Mixxx"}


@dataclass(frozen=True, slots=True)
class Copy:
    track: Track
    present: bool
    playlists: int


@dataclass(frozen=True, slots=True)
class Group:
    name: str
    copies: tuple[Copy, ...]
    """Best first: the first copy is the suggested one to keep."""
    reason: str
    """Why the first copy is suggested."""

    @property
    def key(self) -> GroupKey:
        return frozenset(c.track.id for c in self.copies)


@dataclass(frozen=True, slots=True, kw_only=True)
class MergePlan:
    operations: tuple[LibraryOperation, ...]
    tracks: tuple[TrackChange, ...]
    trash: tuple[TrashFile, ...]
    warnings: tuple[str, ...]


def find_duplicates(store: Store, under: str | os.PathLike[str] | None = None) -> tuple[Group, ...]:
    """The library's duplicate groups, except those marked as not duplicates. Read-only.

    With ``under``, only the groups that have a track under that folder, with all their
    tracks: the copy elsewhere is what makes them duplicates.
    """
    prefix = None if under is None else normalize_path(os.fspath(under)).rstrip("/") + "/"
    library = store.load_library()
    counts = Counter(track for _parent, _index, node in library.walk() for track in set(held(node)))
    marked = store.not_duplicates()
    groups: list[Group] = []
    for tracks in find_groups(library.tracks.values()):
        key = frozenset(t.id for t in tracks)
        if any(key <= ignored for ignored in marked):
            continue
        if prefix is not None and not any(t.path.startswith(prefix) for t in tracks):
            continue
        facts = {
            t.id: Facts(present=Path(t.path_origin).exists(), playlists=counts[t.id])
            for t in tracks
        }
        ranked = rank(tracks, facts)
        copies = tuple(Copy(t, facts[t.id].present, facts[t.id].playlists) for t in ranked.tracks)
        groups.append(
            Group(name=display_name(ranked.tracks[0]), copies=copies, reason=ranked.reason)
        )
    return tuple(sorted(groups, key=lambda g: (g.name.casefold(), g.copies[0].track.path)))


def plan_merge(
    store: Store,
    decisions: Mapping[GroupKey, Decision] | None = None,
    *,
    keep_files: bool = False,
    under: str | os.PathLike[str] | None = None,
) -> MergePlan:
    """Merge each group into its suggested track, or as ``decisions`` say. Changes nothing."""
    decisions = decisions or {}
    operations: list[LibraryOperation] = []
    changes: list[TrackChange] = []
    trash: list[TrashFile] = []
    in_apps: dict[str, list[Track]] = {}
    for group in find_duplicates(store, under):
        decision = decisions.get(group.key)
        if decision == "skip":
            continue
        if decision == "ignore":
            operations.append(IgnoreDuplicates(group.key))
            continue
        tracks = [c.track for c in group.copies]
        if decision is not None:
            tracks.sort(key=lambda t: t.id != decision)
        best, others = tracks[0], tracks[1:]
        keeper = merge(best, others)
        operations.append(MergeTracks(keeper, tuple(t.id for t in others)))
        if keeper != best:
            fields = tuple(
                FieldChange(f.field, f.before, f.after, "merge") for f in diff_tracks(best, keeper)
            )
            changes.append(_change("updated", best, fields=fields))
        for other in others:
            changes.append(_change("merged", other, merged_into=best.path))
            for source, app in _APPS.items():
                if source in other.unmapped:
                    in_apps.setdefault(app, []).append(other)
            if not keep_files and (file := _trash_file(other)) is not None:
                trash.append(file)
    warnings: list[str] = []
    if trash:
        for app, tracks in in_apps.items():
            warnings.extend(
                report(
                    tracks,
                    f"files to trash are in your {app} library, which will list them as missing",
                )
            )
    return MergePlan(
        operations=tuple(operations),
        tracks=tuple(changes),
        trash=tuple(trash),
        warnings=tuple(warnings),
    )


def _trash_file(track: Track) -> TrashFile | None:
    try:
        stat = Path(track.path_origin).stat()
    except OSError:
        return None  # nothing to trash: the file is not on this computer
    return TrashFile(track.path_origin, stat.st_size, stat.st_mtime_ns)


def _change(
    kind: Literal["updated", "merged"],
    track: Track,
    *,
    fields: tuple[FieldChange, ...] = (),
    merged_into: str | None = None,
) -> TrackChange:
    return TrackChange(
        change=kind,
        track_id=track.id,
        path=track.path,
        name=display_name(track),
        fields=fields,
        merged_into=merged_into,
    )
