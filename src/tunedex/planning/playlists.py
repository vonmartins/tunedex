"""Edits of the playlist tree: operations run on a copy of it, then diffed by node id."""

import difflib
import uuid
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TypeAlias

from tunedex.model.errors import ValidationError
from tunedex.model.ids import NodeId, TrackId
from tunedex.model.playlist import (
    Crate,
    Folder,
    MatchMode,
    Node,
    Playlist,
    Rule,
    Smartlist,
    held,
)
from tunedex.model.unmapped import JSONValue
from tunedex.planning.errors import InvalidArgumentError, UnknownPlaylistError
from tunedex.planning.model import NodeChange, NodeKind
from tunedex.query.where import where_rule
from tunedex.rules.conditions import from_rule
from tunedex.rules.errors import RuleError
from tunedex.store.errors import NotFoundError

RuleSpec: TypeAlias = str | Rule
"""A rule as a where expression, or as field, operator and values."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Create:
    kind: NodeKind
    name: str
    parent: str | None = None
    position: int | None = None
    match: str | None = None
    rules: tuple[RuleSpec, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class Add:
    playlist: str
    tracks: tuple[TrackId, ...]
    position: int | None = None
    unique: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class Remove:
    """Entries of a playlist by position, or tracks of a crate."""

    playlist: str
    positions: tuple[int, ...] = ()
    tracks: tuple[TrackId, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class Reorder:
    playlist: str
    positions: tuple[int, ...]
    to: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Rename:
    node: str
    name: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Move:
    node: str
    parent: str | None = None
    position: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Delete:
    node: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SetRules:
    smartlist: str
    rules: tuple[RuleSpec, ...]
    match: str | None = None


PlaylistOperation: TypeAlias = Create | Add | Remove | Reorder | Rename | Move | Delete | SetRules


@dataclass(slots=True, eq=False)
class _Node:
    """A node of the tree being edited; ``parent`` is None at the top."""

    id: NodeId
    kind: NodeKind
    name: str
    parent: "_Node | None" = None
    children: list["_Node"] = field(default_factory=list["_Node"])
    entries: list[TrackId] = field(default_factory=list[TrackId])
    match: MatchMode = MatchMode.ALL
    rules: tuple[Rule, ...] = ()
    unmapped: Mapping[str, JSONValue] = field(default_factory=dict[str, JSONValue])

    def path(self) -> tuple[str, ...]:
        names: list[str] = []
        node: _Node | None = self
        while node is not None:
            names.append(node.name)
            node = node.parent
        return tuple(reversed(names))


@dataclass(frozen=True, slots=True)
class PlaylistEdit:
    """The tree after the edits, and the nodes that change."""

    nodes: tuple[Node, ...]
    changes: tuple[NodeChange, ...]


def edit_playlists(
    nodes: Sequence[Node],
    operations: Sequence[PlaylistOperation],
    track_paths: Mapping[TrackId, str],
) -> PlaylistEdit:
    """Run ``operations`` in order on ``nodes``, whose tracks are ``track_paths``.

    An operation that does not fit raises an error naming its index; nothing is kept.
    """
    if not operations:
        raise InvalidArgumentError("give at least one playlist operation")
    tree = _Tree(nodes, track_paths)
    for index, operation in enumerate(operations):
        try:
            tree.run(operation)
        except UnknownPlaylistError as error:
            raise UnknownPlaylistError(error.path, error.suggestions, operation=index) from None
        except InvalidArgumentError as error:
            raise InvalidArgumentError(f"operation {index}: {error}") from None
        except NotFoundError as error:
            raise NotFoundError(f"operation {index}: {error}") from None
    edited = tree.frozen()
    return PlaylistEdit(edited, diff_by_id(nodes, edited, track_paths))


class _Tree:
    def __init__(self, nodes: Sequence[Node], track_paths: Mapping[TrackId, str]) -> None:
        self.top: list[_Node] = [self._thaw(node, None) for node in nodes]
        self.tracks = track_paths

    def _thaw(self, node: Node, parent: _Node | None) -> _Node:
        mirror = _Node(node.id, _kind(node), node.name, parent, unmapped=node.unmapped)
        match node:
            case Folder():
                mirror.children = [self._thaw(child, mirror) for child in node.children]
            case Playlist():
                mirror.entries = list(node.entries)
            case Crate():
                mirror.entries = list(node.tracks)
            case Smartlist():
                mirror.match, mirror.rules = node.match, node.rules
        return mirror

    def frozen(self) -> tuple[Node, ...]:
        return tuple(_freeze(node) for node in self.top)

    # References

    def walk(self) -> Iterator[_Node]:
        stack = list(reversed(self.top))
        while stack:
            node = stack.pop()
            yield node
            stack.extend(reversed(node.children))

    def find(self, ref: str) -> _Node:
        nodes = list(self.walk())
        try:
            wanted = uuid.UUID(ref)
        except ValueError:
            pass
        else:
            for node in nodes:
                if node.id == wanted:
                    return node
        path = tuple(part for part in ref.strip("/").split("/") if part)
        for node in nodes:
            if node.path() == path:
                return node
        known = ["/".join(node.path()) for node in nodes]
        raise UnknownPlaylistError(ref, difflib.get_close_matches(ref, known, n=3))

    def siblings(self, parent: _Node | None) -> list[_Node]:
        return self.top if parent is None else parent.children

    def folder(self, ref: str | None) -> _Node | None:
        if ref is None:
            return None
        node = self.find(ref)
        if node.kind != "folder":
            raise InvalidArgumentError(f"{_show(node)} is not a folder")
        return node

    def playlist(self, ref: str, *, crate: bool = False) -> _Node:
        """The playlist ``ref`` names, or with ``crate`` also the crate."""
        node = self.find(ref)
        if node.kind != "playlist" and not (crate and node.kind == "crate"):
            wanted = "a playlist or a crate" if crate else "a playlist"
            raise InvalidArgumentError(f"{_show(node)} is a {node.kind}, not {wanted}")
        return node

    # Operations

    def run(self, operation: PlaylistOperation) -> None:
        match operation:
            case Create():
                self.create(operation)
            case Add():
                self.add(operation)
            case Remove():
                self.remove(operation)
            case Reorder(playlist=playlist, positions=positions, to=to):
                node = self.playlist(playlist)
                chosen = _positions(positions, len(node.entries))
                if len(set(chosen)) != len(chosen):
                    raise InvalidArgumentError("an entry position is given twice")
                moved = [node.entries[i] for i in chosen]
                rest = [e for i, e in enumerate(node.entries) if i not in set(chosen)]
                if not 0 <= to <= len(rest):
                    raise InvalidArgumentError(f"position {to} is out of range")
                node.entries = rest[:to] + moved + rest[to:]
            case Rename(node=ref, name=name):
                self.find(ref).name = _name(name)
            case Move(node=ref, parent=parent, position=position):
                self.move(self.find(ref), self.folder(parent), position)
            case Delete(node=ref):
                node = self.find(ref)
                self.siblings(node.parent).remove(node)
            case SetRules(smartlist=ref, rules=rules, match=match):
                node = self.find(ref)
                if node.kind != "smartlist":
                    raise InvalidArgumentError(f"{_show(node)} is a {node.kind}, not a smartlist")
                node.rules = _rules(rules)
                if match is not None:
                    node.match = _match(match)

    def create(self, operation: Create) -> None:
        parent = self.folder(operation.parent)
        node = _Node(NodeId(uuid.uuid4()), operation.kind, _name(operation.name), parent)
        if operation.kind == "smartlist":
            node.match = _match(operation.match or "all")
            node.rules = _rules(operation.rules)
        elif operation.match is not None or operation.rules:
            raise InvalidArgumentError(f"only a smartlist has rules, not a {operation.kind}")
        _insert(self.siblings(parent), node, operation.position)

    def add(self, operation: Add) -> None:
        node = self.playlist(operation.playlist, crate=True)
        for track in operation.tracks:
            if track not in self.tracks:
                raise NotFoundError(f"no track has the id {track}")
        tracks = list(operation.tracks)
        if node.kind == "crate" and operation.position is not None:
            raise InvalidArgumentError(f"{_show(node)} is a crate: its tracks have no position")
        if operation.unique or node.kind == "crate":
            seen = set(node.entries)
            unique: list[TrackId] = []
            for track in tracks:
                if track not in seen:
                    seen.add(track)
                    unique.append(track)
            tracks = unique
        at = len(node.entries) if operation.position is None else operation.position
        if not 0 <= at <= len(node.entries):
            raise InvalidArgumentError(f"position {at} is out of range")
        node.entries[at:at] = tracks

    def remove(self, operation: Remove) -> None:
        node = self.playlist(operation.playlist, crate=True)
        if node.kind == "playlist":
            if operation.tracks:
                raise InvalidArgumentError(
                    f"{_show(node)} is a playlist: remove its entries by position"
                )
            gone = set(_positions(operation.positions, len(node.entries)))
            node.entries = [e for i, e in enumerate(node.entries) if i not in gone]
            return
        if operation.positions:
            raise InvalidArgumentError(f"{_show(node)} is a crate: remove its tracks by id")
        held = set(node.entries)
        for track in operation.tracks:
            if track not in held:
                raise InvalidArgumentError(f"{_show(node)} does not hold the track {track}")
        gone_tracks = set(operation.tracks)
        node.entries = [t for t in node.entries if t not in gone_tracks]

    def move(self, node: _Node, parent: _Node | None, position: int | None) -> None:
        ancestor = parent
        while ancestor is not None:
            if ancestor is node:
                raise InvalidArgumentError(f"{_show(node)} cannot be moved into itself")
            ancestor = ancestor.parent
        self.siblings(node.parent).remove(node)
        node.parent = parent
        _insert(self.siblings(parent), node, position)


def _insert(siblings: list[_Node], node: _Node, position: int | None) -> None:
    at = len(siblings) if position is None else position
    if not 0 <= at <= len(siblings):
        raise InvalidArgumentError(f"position {at} is out of range")
    siblings.insert(at, node)


def _positions(positions: Sequence[int], length: int) -> list[int]:
    for position in positions:
        if not 0 <= position < length:
            raise InvalidArgumentError(f"entry position {position} is out of range")
    return list(positions)


def _name(name: str) -> str:
    if not name.strip():
        raise InvalidArgumentError("a name must not be empty")
    return name


def _match(match: str) -> MatchMode:
    try:
        return MatchMode(match)
    except ValueError:
        raise InvalidArgumentError(f"match must be 'all' or 'any', not {match!r}") from None


def _rules(specs: Sequence[RuleSpec]) -> tuple[Rule, ...]:
    rules: list[Rule] = []
    for spec in specs:
        try:
            if isinstance(spec, str):
                rules.append(where_rule(spec))
            else:
                from_rule(spec)
                rules.append(spec)
        except (RuleError, ValidationError) as error:
            raise InvalidArgumentError(f"rule {error}") from None
    return tuple(rules)


def _kind(node: Node) -> NodeKind:
    match node:
        case Folder():
            return "folder"
        case Playlist():
            return "playlist"
        case Crate():
            return "crate"
        case Smartlist():
            return "smartlist"


def _show(node: _Node) -> str:
    return repr("/".join(node.path()))


def _freeze(node: _Node) -> Node:
    if node.kind == "folder":
        children = tuple(_freeze(child) for child in node.children)
        return Folder(id=node.id, name=node.name, children=children, unmapped=node.unmapped)
    if node.kind == "playlist":
        entries = tuple(node.entries)
        return Playlist(id=node.id, name=node.name, entries=entries, unmapped=node.unmapped)
    if node.kind == "crate":
        tracks = tuple(node.entries)
        return Crate(id=node.id, name=node.name, tracks=tracks, unmapped=node.unmapped)
    return Smartlist(
        id=node.id, name=node.name, match=node.match, rules=node.rules, unmapped=node.unmapped
    )


# Diffing


@dataclass(frozen=True, slots=True)
class _Placed:
    path: tuple[str, ...]
    node: Node
    parent: NodeId | None
    index: int
    """The node's place among its parent's children."""


def _placed(nodes: Sequence[Node]) -> dict[NodeId, _Placed]:
    placed: dict[NodeId, _Placed] = {}
    stack: list[tuple[tuple[str, ...], Node, NodeId | None, int]] = [
        ((n.name,), n, None, i) for i, n in reversed(list(enumerate(nodes)))
    ]
    while stack:
        path, node, parent, index = stack.pop()
        placed[node.id] = _Placed(path, node, parent, index)
        if isinstance(node, Folder):
            stack.extend(
                ((*path, child.name), child, node.id, i)
                for i, child in reversed(list(enumerate(node.children)))
            )
    return placed


def _moved(old: Mapping[NodeId, _Placed], new: Mapping[NodeId, _Placed]) -> set[NodeId]:
    """The nodes placed elsewhere among the siblings they had and still have.

    The siblings that keep their relative order (the longest such run) stay; the others
    moved. Nodes added, removed, or taken to another folder are not counted.
    """
    by_parent: dict[NodeId | None, list[_Placed]] = {}
    for node_id, now in new.items():
        was = old.get(node_id)
        if was is not None and was.parent == now.parent:
            by_parent.setdefault(now.parent, []).append(now)
    moved: set[NodeId] = set()
    for siblings in by_parent.values():
        siblings.sort(key=lambda p: p.index)
        before = [old[p.node.id].index for p in siblings]
        kept = _longest_increasing(before)
        moved.update(p.node.id for i, p in enumerate(siblings) if i not in kept)
    return moved


def _longest_increasing(values: Sequence[int]) -> set[int]:
    """The indexes of a longest strictly increasing subsequence of ``values``."""
    tails: list[int] = []  # index in values of the smallest tail of each length
    previous: list[int | None] = [None] * len(values)
    for i, value in enumerate(values):
        lo, hi = 0, len(tails)
        while lo < hi:
            mid = (lo + hi) // 2
            if values[tails[mid]] < value:
                lo = mid + 1
            else:
                hi = mid
        previous[i] = tails[lo - 1] if lo else None
        if lo == len(tails):
            tails.append(i)
        else:
            tails[lo] = i
    kept: set[int] = set()
    at = tails[-1] if tails else None
    while at is not None:
        kept.add(at)
        at = previous[at]
    return kept


def diff_by_id(
    before: Sequence[Node], after: Sequence[Node], track_paths: Mapping[TrackId, str]
) -> tuple[NodeChange, ...]:
    """The nodes added, updated or removed from ``before`` to ``after``, matched by id."""
    old, new = _placed(before), _placed(after)
    moved = _moved(old, new)
    changes: list[NodeChange] = []
    for node_id, now in new.items():
        was = old.get(node_id)
        kind = _kind(now.node)
        if was is None:
            added = held(now.node)
            changes.append(
                NodeChange(
                    change="added",
                    path=now.path,
                    kind=kind,
                    entries_added=tuple(track_paths[t] for t in added),
                )
            )
            continue
        change = _updated(was, now, track_paths, moved=node_id in moved)
        if change is not None:
            changes.append(change)
    changes.extend(
        NodeChange(change="removed", path=was.path, kind=_kind(was.node))
        for node_id, was in old.items()
        if node_id not in new
    )
    return tuple(changes)


def _updated(
    was: _Placed, now: _Placed, track_paths: Mapping[TrackId, str], *, moved: bool
) -> NodeChange | None:
    renamed = was.path if was.path != now.path else None
    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    reordered = False
    other = False
    if isinstance(was.node, Playlist) and isinstance(now.node, Playlist):
        before, after = Counter(was.node.entries), Counter(now.node.entries)
        added = tuple(track_paths[t] for t in (after - before).elements())
        removed = tuple(track_paths[t] for t in (before - after).elements())
        kept_before = _kept(was.node.entries, after)
        kept_after = _kept(now.node.entries, before)
        reordered = kept_before != kept_after
    elif isinstance(was.node, Crate) and isinstance(now.node, Crate):
        before_set, after_set = set(was.node.tracks), set(now.node.tracks)
        added = tuple(track_paths[t] for t in now.node.tracks if t not in before_set)
        removed = tuple(track_paths[t] for t in was.node.tracks if t not in after_set)
    elif isinstance(was.node, Smartlist) and isinstance(now.node, Smartlist):
        other = (was.node.match, was.node.rules) != (now.node.match, now.node.rules)
    if not (renamed or added or removed or reordered or other or moved):
        return None
    return NodeChange(
        change="updated",
        path=now.path,
        kind=_kind(now.node),
        entries_added=added,
        entries_removed=removed,
        reordered=reordered,
        renamed_from=renamed,
        moved=moved,
    )


def _kept(entries: Sequence[TrackId], other: Counter[TrackId]) -> list[TrackId]:
    """The entries that ``other`` also holds, as many times as it does, in order."""
    left = Counter(other)
    kept: list[TrackId] = []
    for entry in entries:
        if left[entry] > 0:
            left[entry] -= 1
            kept.append(entry)
    return kept


__all__ = [
    "Add",
    "Create",
    "Delete",
    "Move",
    "PlaylistEdit",
    "PlaylistOperation",
    "Remove",
    "Rename",
    "Reorder",
    "RuleSpec",
    "SetRules",
    "diff_by_id",
    "edit_playlists",
]
