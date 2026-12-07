"""Read-only views of the library: track selections, one track, the status, the playlists."""

import os
import uuid
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tunedex.model.errors import ValidationError
from tunedex.model.ids import TrackId
from tunedex.model.library import Library
from tunedex.model.paths import normalize_path
from tunedex.model.playlist import Folder, Playlist, Smartlist
from tunedex.model.track import Track
from tunedex.planning.deduplicating import find_duplicates
from tunedex.planning.model import NodeKind
from tunedex.planning.selection import resolve_paths
from tunedex.planning.tree import kind_of, show_path, walk
from tunedex.query.search import matcher as search_matcher
from tunedex.rules.conditions import Condition, field_kind, from_rule, holds
from tunedex.rules.errors import RuleError
from tunedex.snapshots import Snapshot, SnapshotStore
from tunedex.store import NotFoundError, Store
from tunedex.store.source_state import SourceInfo


def present(track: Track) -> bool:
    """Whether the track's file exists on this computer."""
    return Path(track.path_origin).exists()


@dataclass(frozen=True, slots=True)
class Sort:
    """An order of tracks by one field, as ``where`` expressions name fields."""

    field: str
    descending: bool = False


POSITION = "position"
"""The sort field that orders tracks as their one selected playlist lists them."""


@dataclass(frozen=True, slots=True)
class TrackPage:
    """One page of a track selection, and how many tracks the whole selection has."""

    tracks: tuple[Track, ...]
    total: int
    duration_us: int = 0
    """The summed length of the whole selection; tracks without a length count as 0."""


def select(
    store: Store,
    *,
    where: Sequence[Condition] = (),
    any_of: Sequence[Condition] = (),
    search: str | None = None,
    under: str | os.PathLike[str] | None = None,
    playlists: Sequence[str] = (),
    sources: Sequence[str] = (),
    missing: bool = False,
    sort: Sort | None = None,
    library: Library | None = None,
) -> list[Track]:
    """The tracks every given filter keeps, by artist, title and path, ignoring case.

    ``where`` conditions must all hold and, when given, at least one of ``any_of``.
    ``search`` keeps tracks holding each of its words in a searched field (see
    ``tunedex.query.search``). ``playlists`` are paths such as ``Sets/Friday``; a folder
    stands for every playlist and smartlist under it. ``sources`` are source names, or
    kinds such as ``mixxx`` for every source of that kind; one that matches no source
    raises ``RuleError``.

    With ``sort``, tracks are ordered by that field instead: text ignoring case, tracks
    without a value last, ties by artist, title and path. An unknown sort field raises
    ``RuleError`` naming it. The field ``position`` orders tracks as the one playlist in
    ``playlists`` lists them, each at its first entry; it raises ``RuleError`` unless
    ``playlists`` names exactly one playlist. ``library``, when given, is the store's
    library already loaded: tracks are selected from it without reading the store.
    """
    order: dict[TrackId, int] | None = None
    value_of = None
    if sort is not None and sort.field == POSITION:
        library = library or store.load_library()
        order = _positions(library, playlists)
    elif sort is not None:
        value_of = _sort_value(sort.field)
    matches = search_matcher(search or "")
    linked = _source_tracks(store, sources) if sources else None
    if library is not None:
        tracks = list(library.tracks.values())
        if under is not None:
            prefix = normalize_path(os.fspath(under)).rstrip("/") + "/"
            tracks = [t for t in tracks if t.path.startswith(prefix)]
    elif under is None:
        tracks = store.list_tracks()
    else:
        tracks = store.list_tracks_under(os.fspath(under))
    if playlists:
        library = library or store.load_library()
        wanted = in_playlists(library, playlists)
        tracks = [t for t in tracks if t.id in wanted]
    if linked is not None:
        tracks = [t for t in tracks if t.id in linked]
    tracks = [t for t in tracks if all(c.holds(t) for c in where)]
    if any_of:
        tracks = [t for t in tracks if any(c.holds(t) for c in any_of)]
    if matches is not None:
        tracks = [t for t in tracks if matches(t)]
    if missing:
        tracks = [t for t in tracks if not present(t)]
    tracks.sort(key=_order)
    if sort is not None and order is not None:
        positions = order
        tracks.sort(key=lambda t: positions[t.id], reverse=sort.descending)
        return tracks
    if sort is None or value_of is None:
        return tracks
    values = [(value_of(t), t) for t in tracks]
    valued = [(v, t) for v, t in values if v is not None]
    # Python's sort is stable, also in reverse: ties keep the default order.
    valued.sort(key=lambda pair: pair[0], reverse=sort.descending)
    return [t for _, t in valued] + [t for v, t in values if v is None]


def select_page(
    store: Store,
    *,
    where: Sequence[Condition] = (),
    any_of: Sequence[Condition] = (),
    search: str | None = None,
    under: str | os.PathLike[str] | None = None,
    playlists: Sequence[str] = (),
    sources: Sequence[str] = (),
    missing: bool = False,
    sort: Sort | None = None,
    offset: int = 0,
    limit: int | None = None,
    library: Library | None = None,
) -> TrackPage:
    """The tracks ``select`` gives from position ``offset`` (from 0), at most ``limit``.

    ``total`` and ``duration_us`` count the whole selection. An offset past the end gives
    an empty page; a negative ``offset`` or a ``limit`` below 1 raises ``ValueError``.
    """
    if offset < 0:
        raise ValueError(f"offset must be 0 or more, got {offset}")
    if limit is not None and limit < 1:
        raise ValueError(f"limit must be 1 or more, got {limit}")
    tracks = select(
        store,
        where=where,
        any_of=any_of,
        search=search,
        under=under,
        playlists=playlists,
        sources=sources,
        missing=missing,
        sort=sort,
        library=library,
    )
    end = None if limit is None else offset + limit
    duration = sum(t.duration_us or 0 for t in tracks)
    return TrackPage(tuple(tracks[offset:end]), len(tracks), duration)


def _source_tracks(store: Store, names: Sequence[str]) -> set[TrackId]:
    """The tracks linked to any source named, by full name or by kind."""
    known = [s.name for s in store.sources()]
    found: set[TrackId] = set()
    for name in names:
        matched = [k for k in known if k == name or k.startswith(f"{name}-")]
        if not matched:
            listed = ", ".join(known) or "none"
            raise RuleError(f"no source is named {name!r} (sources: {listed})")
        for source in matched:
            found |= store.source_tracks(source)
    return found


def _positions(library: Library, playlists: Sequence[str]) -> dict[TrackId, int]:
    """Each track's first index in the one playlist at ``playlists``."""
    if len(playlists) == 1:
        (node_id,) = resolve_paths(library, playlists)
        node = next(p.node for p in walk(library) if p.node.id == node_id)
        if isinstance(node, Playlist):
            order: dict[TrackId, int] = {}
            for index, track_id in enumerate(node.entries):
                order.setdefault(track_id, index)
            return order
    raise RuleError("the sort field position needs exactly one playlist, not a smartlist or folder")


def _sort_value(field: str) -> Callable[[Track], Any] | None:
    """How to read ``field`` for sorting: ``None`` from it means no value."""
    kind = field_kind(field)
    if kind == "text":
        return lambda t: (getattr(t, field) or "").casefold() or None
    if kind == "key":
        return lambda t: None if t.key is None else _key_order(t.key.open_key())
    if kind == "list":
        return lambda t: " ".join(t.tags).casefold() or None
    return lambda t: getattr(t, field)


def _key_order(open_key: str) -> tuple[int, str]:
    return int(open_key[:-1]), open_key[-1]


def _order(track: Track) -> tuple[str, str, str]:
    return ((track.artist or "").casefold(), (track.title or "").casefold(), track.path)


def in_playlists(library: Library, paths: Iterable[str]) -> set[TrackId]:
    """The tracks of the playlists and smartlists at ``paths`` or under those folders."""
    chosen = resolve_paths(library, paths)
    found: set[TrackId] = set()
    for placed in walk(library):
        if placed.node.id not in chosen and chosen.isdisjoint(placed.ancestors):
            continue
        found.update(_entries(library, placed.node))
    return found


def _entries(library: Library, node: Playlist | Smartlist | Folder) -> Iterable[TrackId]:
    if isinstance(node, Playlist):
        return node.entries
    if isinstance(node, Smartlist):
        conditions = [from_rule(rule) for rule in node.rules]
        return [t.id for t in library.tracks.values() if holds(conditions, node.match, t)]
    return ()


# One track


@dataclass(frozen=True, slots=True)
class TrackView:
    """One track with where it is used: its playlists and the sources it came from."""

    track: Track
    present: bool
    """Whether the file is on this computer."""
    playlists: tuple[str, ...]
    """Paths of the playlists and smartlists that hold the track, in tree order."""
    sources: tuple[str, ...]
    """The names of the sources the track was imported from, sorted."""


def find_track(store: Store, ref: str) -> Track:
    """The track whose id or path is ``ref``; ``NotFoundError`` naming it otherwise."""
    try:
        return store.get_track(TrackId(uuid.UUID(ref)))
    except (ValueError, NotFoundError):
        pass
    try:
        track = store.find_track_by_path(ref)
    except ValidationError:
        track = None
    if track is None:
        raise NotFoundError(f"no track has the id or path {ref}")
    return track


def track_view(store: Store, ref: str) -> TrackView:
    """The track whose id or path is ``ref``, with its playlists and sources."""
    track = find_track(store, ref)
    library = store.load_library()
    playlists = tuple(
        show_path(placed.path)
        for placed in walk(library)
        if not isinstance(placed.node, Folder) and track.id in set(_entries(library, placed.node))
    )
    return TrackView(track, present(track), playlists, tuple(store.sources_of(track.id)))


# Status


@dataclass(frozen=True, slots=True)
class Status:
    """Counts that summarize the library, its sources and its snapshots."""

    tracks: int
    missing: int
    playlists: int
    smartlists: int
    folders: int
    sources: tuple[SourceInfo, ...]
    snapshots: tuple[Snapshot, ...]
    """The newest snapshot of each target, by target name."""
    duplicate_groups: int


def status(store: Store, snapshots: SnapshotStore) -> Status:
    """The summary that ``tunedex status`` shows."""
    library = store.load_library()
    kinds = [kind_of(placed.node) for placed in walk(library)]
    newest = (snapshots.list(target) for target in snapshots.targets())
    return Status(
        tracks=len(library.tracks),
        missing=sum(not present(t) for t in library.tracks.values()),
        playlists=kinds.count("playlist"),
        smartlists=kinds.count("smartlist"),
        folders=kinds.count("folder"),
        sources=tuple(store.sources()),
        snapshots=tuple(found[0] for found in newest if found),
        duplicate_groups=len(find_duplicates(store)),
    )


# Playlists


@dataclass(frozen=True, slots=True)
class TreeNode:
    """A folder, playlist or smartlist in the playlist tree."""

    name: str
    kind: NodeKind
    depth: int
    tracks: int | None
    """Tracks in a playlist or selected by a smartlist; ``None`` for folders."""
    path: str


def playlist_tree(store: Store) -> list[TreeNode]:
    """Every folder, playlist and smartlist, depth first in tree order."""
    library = store.load_library()
    return [
        TreeNode(
            name=placed.node.name,
            kind=kind_of(placed.node),
            depth=len(placed.ancestors),
            tracks=None
            if isinstance(placed.node, Folder)
            else len(set(_entries(library, placed.node))),
            path=show_path(placed.path),
        )
        for placed in walk(library)
    ]
