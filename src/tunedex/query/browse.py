"""Read-only views of the library: track selections, one track, the status, the playlists."""

import dataclasses
import os
import uuid
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeAlias

from tunedex.model.encoding import to_json
from tunedex.model.errors import ValidationError
from tunedex.model.ids import TrackId
from tunedex.model.library import Library
from tunedex.model.paths import normalize_path
from tunedex.model.playlist import Crate, Folder, Node, Playlist, Smartlist, held
from tunedex.model.track import Track
from tunedex.model.unmapped import JSONValue
from tunedex.planning.deduplicating import find_duplicates
from tunedex.planning.errors import InvalidArgumentError, UnknownPlaylistError
from tunedex.planning.model import NodeKind
from tunedex.planning.selection import resolve_paths
from tunedex.planning.tree import kind_of, show_path, walk
from tunedex.query.search import matcher as search_matcher
from tunedex.query.where import rule_where
from tunedex.rules.conditions import Condition, field_kind, from_rule, holds, track_value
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
    positions: tuple[int | None, ...] = ()
    """Each row's entry position in its playlist, for rows by entry; else None per row."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Selection:
    """Which tracks an operation covers: the filters of ``select``, all of which must hold."""

    tracks: tuple[str, ...] | None = None
    """Track ids or paths; ``None`` for no such filter."""
    where: tuple[Condition, ...] = ()
    any_of: tuple[Condition, ...] = ()
    search: str | None = None
    under: str | os.PathLike[str] | None = None
    playlists: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    missing: bool = False

    @property
    def empty(self) -> bool:
        """Whether no filter is given, so that every track is selected."""
        return (
            self.tracks is None
            and not self.where
            and not self.any_of
            and not self.search
            and self.under is None
            and not self.playlists
            and not self.sources
            and not self.missing
        )

    @property
    def only_under(self) -> bool:
        """Whether the folder is the only filter given."""
        return self.under is not None and dataclasses.replace(self, under=None).empty

    def within(self, under: str | os.PathLike[str] | None) -> "Selection":
        """This selection also limited to the tracks under ``under``, when given."""
        if under is None:
            return self
        if self.under is not None and Path(self.under) != Path(under):
            raise InvalidArgumentError("give the folder of a selection once")
        return dataclasses.replace(self, under=under)


def select_tracks(
    store: Store, selection: Selection | None = None, *, library: Library | None = None
) -> list[Track]:
    """The tracks ``selection`` keeps, in ``select``'s order; every track without one."""
    chosen = selection or Selection()
    return select(
        store,
        tracks=chosen.tracks,
        where=chosen.where,
        any_of=chosen.any_of,
        search=chosen.search,
        under=chosen.under,
        playlists=chosen.playlists,
        sources=chosen.sources,
        missing=chosen.missing,
        library=library,
    )


def select(
    store: Store,
    *,
    tracks: Sequence[str] | None = None,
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

    ``tracks`` are track ids or paths; one that no track has raises ``NotFoundError``
    naming it, and an empty list raises ``InvalidArgumentError``.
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
    named = None if tracks is None else _named_tracks(store, tracks)
    matches = search_matcher(search or "")
    linked = _source_tracks(store, sources) if sources else None
    selected: list[Track]
    if library is not None:
        selected = list(library.tracks.values())
        if under is not None:
            prefix = normalize_path(os.fspath(under)).rstrip("/") + "/"
            selected = [t for t in selected if t.path.startswith(prefix)]
    elif under is None:
        selected = store.list_tracks()
    else:
        selected = store.list_tracks_under(os.fspath(under))
    if named is not None:
        selected = [t for t in selected if t.id in named]
    if playlists:
        library = library or store.load_library()
        wanted = in_playlists(library, playlists)
        selected = [t for t in selected if t.id in wanted]
    if linked is not None:
        selected = [t for t in selected if t.id in linked]
    selected = [t for t in selected if all(c.holds(t) for c in where)]
    if any_of:
        selected = [t for t in selected if any(c.holds(t) for c in any_of)]
    if matches is not None:
        selected = [t for t in selected if matches(t)]
    if missing:
        selected = [t for t in selected if not present(t)]
    selected.sort(key=_order)
    if sort is not None and order is not None:
        positions = order
        selected.sort(key=lambda t: positions[t.id], reverse=sort.descending)
        return selected
    if sort is None or value_of is None:
        return selected
    values = [(value_of(t), t) for t in selected]
    valued = [(v, t) for v, t in values if v is not None]
    # Python's sort is stable, also in reverse: ties keep the default order.
    valued.sort(key=lambda pair: pair[0], reverse=sort.descending)
    return [t for _, t in valued] + [t for v, t in values if v is None]


def select_page(
    store: Store,
    *,
    tracks: Sequence[str] | None = None,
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
    rows = select_rows(
        store,
        tracks=tracks,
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
    duration = sum(t.duration_us or 0 for t, _ in rows)
    page = rows[offset:end]
    return TrackPage(tuple(t for t, _ in page), len(rows), duration, tuple(p for _, p in page))


Row: TypeAlias = tuple[Track, int | None]
"""A selected track, with its entry position when rows are by playlist entry."""


def select_rows(
    store: Store,
    *,
    tracks: Sequence[str] | None = None,
    where: Sequence[Condition] = (),
    any_of: Sequence[Condition] = (),
    search: str | None = None,
    under: str | os.PathLike[str] | None = None,
    playlists: Sequence[str] = (),
    sources: Sequence[str] = (),
    missing: bool = False,
    sort: Sort | None = None,
    library: Library | None = None,
) -> list[Row]:
    """The rows of ``select``: one per track, or per entry with the ``position`` sort.

    Sorted by ``position``, every entry of the one playlist whose track ``select`` keeps
    is a row, a repeated track once per entry, with its entry position from 0.
    """
    if sort is not None and sort.field == POSITION:
        library = library or store.load_library()
    chosen = select(
        store,
        tracks=tracks,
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
    if sort is None or sort.field != POSITION or library is None:
        return [(t, None) for t in chosen]
    kept = {t.id: t for t in chosen}
    rows: list[Row] = [
        (kept[track_id], index)
        for index, track_id in enumerate(_playlist(library, playlists).entries)
        if track_id in kept
    ]
    return rows[::-1] if sort.descending else rows


def _named_tracks(store: Store, refs: Sequence[str]) -> set[TrackId]:
    """The ids of the tracks whose id or path is each of ``refs``."""
    if not refs:
        raise InvalidArgumentError("the list of tracks is empty; leave it out for every track")
    return {find_track(store, ref).id for ref in refs}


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
    order: dict[TrackId, int] = {}
    for index, track_id in enumerate(_playlist(library, playlists).entries):
        order.setdefault(track_id, index)
    return order


def _playlist(library: Library, playlists: Sequence[str]) -> Playlist:
    """The one playlist ``playlists`` names, for the ``position`` sort."""
    if len(playlists) == 1:
        (node_id,) = resolve_paths(library, playlists)
        node = next(p.node for p in walk(library) if p.node.id == node_id)
        if isinstance(node, Playlist):
            return node
        if isinstance(node, Crate):
            raise RuleError("a crate has no positions: sort its tracks by another field")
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
    if kind == "outcome":
        return lambda t: None if t.enrich is None else t.enrich.outcome.value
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


def _entries(library: Library, node: Node) -> Iterable[TrackId]:
    if isinstance(node, Smartlist):
        conditions = [from_rule(rule) for rule in node.rules]
        return [t.id for t in library.tracks.values() if holds(conditions, node.match, t)]
    return held(node)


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
    crates: int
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
        crates=kinds.count("crate"),
        smartlists=kinds.count("smartlist"),
        folders=kinds.count("folder"),
        sources=tuple(store.sources()),
        snapshots=tuple(found[0] for found in newest if found),
        duplicate_groups=len(find_duplicates(store)),
    )


# Playlists


@dataclass(frozen=True, slots=True)
class TreeNode:
    """A folder, playlist, crate or smartlist in the playlist tree."""

    id: str
    """Stays the same while the node exists, through renames and moves."""
    name: str
    kind: NodeKind
    depth: int
    tracks: int | None
    """Tracks in a playlist or crate, or selected by a smartlist; ``None`` for folders."""
    path: str
    entries: int | None = None
    """A playlist's entries, a repeated track counted each time; ``None`` for others."""


def playlist_tree(store: Store) -> list[TreeNode]:
    """Every folder, playlist, crate and smartlist, depth first in tree order."""
    library = store.load_library()
    return [
        TreeNode(
            id=str(placed.node.id),
            name=placed.node.name,
            kind=kind_of(placed.node),
            depth=len(placed.ancestors),
            tracks=None
            if isinstance(placed.node, Folder)
            else len(set(_entries(library, placed.node))),
            path=show_path(placed.path),
            entries=len(placed.node.entries) if isinstance(placed.node, Playlist) else None,
        )
        for placed in walk(library)
    ]


@dataclass(frozen=True, slots=True)
class RuleView:
    """A smartlist rule, with the where expression that writes it when there is one."""

    field: str
    op: str
    values: tuple[JSONValue, ...]
    where: str | None


@dataclass(frozen=True, slots=True)
class NodeView:
    """One node of the tree; ``match`` and ``rules`` only for smartlists."""

    id: str
    name: str
    kind: NodeKind
    path: str
    tracks: int | None
    entries: int | None = None
    match: str | None = None
    rules: tuple[RuleView, ...] | None = None


def playlist_view(store: Store, ref: str) -> NodeView:
    """The node whose id or path is ``ref``; ``UnknownPlaylistError`` when there is none."""
    library = store.load_library()
    placed = list(walk(library))
    found = next((p for p in placed if str(p.node.id) == ref.strip().lower()), None)
    if found is None:
        path = tuple(part for part in ref.strip("/").split("/") if part)
        found = next((p for p in placed if p.path == path), None)
    if found is None:
        resolve_paths(library, [ref])  # raises with suggestions
        raise UnknownPlaylistError(ref)
    node = found.node
    view = NodeView(
        id=str(node.id),
        name=node.name,
        kind=kind_of(node),
        path=show_path(found.path),
        tracks=None if isinstance(node, Folder) else len(set(_entries(library, node))),
        entries=len(node.entries) if isinstance(node, Playlist) else None,
    )
    if not isinstance(node, Smartlist):
        return view
    rules = tuple(RuleView(r.field, r.operator, r.values, rule_where(r)) for r in node.rules)
    return dataclasses.replace(view, match=node.match.value, rules=rules)


# Library folders


@dataclass(frozen=True, slots=True)
class LibraryFolder:
    """A music folder of the library, and whether it is a directory on this computer now."""

    path: str
    found: bool
    main: bool = False
    """Whether ``tunedex organize`` moves the files into this folder."""


def library_folders(store: Store) -> list[LibraryFolder]:
    """The library folders, in the order they were added."""
    main = store.main_library_folder()
    return [
        LibraryFolder(path, Path(path).is_dir(), path == main) for path in store.library_folders()
    ]


# Field values


@dataclass(frozen=True, slots=True)
class FieldValue:
    """One value of a field, as ``FIELD=VALUE`` in ``where`` takes it, and how many
    selected tracks hold it."""

    value: JSONValue
    count: int


@dataclass(frozen=True, slots=True)
class FieldValues:
    field: str
    values: tuple[FieldValue, ...]
    total: int
    """The number of distinct values before the limit."""
    empty: int
    """The number of selected tracks without a value."""


def field_values(
    store: Store, field: str, selection: Selection | None = None, *, limit: int | None = None
) -> FieldValues:
    """The distinct values of ``field`` among the selected tracks, most held first.

    Values are grouped as ``where`` compares them, so ``field=value`` selects exactly
    ``count`` tracks: text and tags ignore case, and each tag counts on its own.
    """
    try:
        kind = field_kind(field)
    except RuleError as error:
        raise InvalidArgumentError(str(error)) from None
    if limit is not None and limit < 1:
        raise InvalidArgumentError(f"the limit must be at least 1, not {limit}")
    groups: dict[object, Counter[JSONValue]] = {}
    empty = 0
    for track in select_tracks(store, selection):
        value = track_value(track, field)
        if value is None or value == "" or value == ():
            empty += 1
            continue
        for group, shown in _value_groups(kind, value):
            groups.setdefault(group, Counter())[shown] += 1
    found = [
        FieldValue(_spelling(spellings), sum(spellings.values())) for spellings in groups.values()
    ]
    found.sort(key=lambda v: (-v.count, _value_order(v.value)))
    return FieldValues(field, tuple(found[:limit]), len(found), empty)


def _value_groups(kind: str, value: Any) -> Iterable[tuple[object, JSONValue]]:
    """The groups a value counts in, each with the value as shown."""
    match kind:
        case "text":
            yield str(value).casefold(), str(value)
        case "list":
            tags: dict[str, str] = {}
            for tag in value:
                tags.setdefault(str(tag).casefold(), str(tag))
            yield from tags.items()
        case "key":
            yield value, value.open_key()
        case _:
            yield value, to_json(value)


def _spelling(spellings: Counter[JSONValue]) -> JSONValue:
    """The most used spelling of a group, the first in sorted order on a tie."""
    return min(spellings, key=lambda s: (-spellings[s], str(s)))


def _value_order(value: JSONValue) -> tuple[int, float, str]:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return (0, value, "")
    return (1, 0, str(value).casefold())
