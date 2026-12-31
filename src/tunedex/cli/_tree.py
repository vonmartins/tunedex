"""What the playlist commands share: nodes found by reference and kind, positions from 1."""

from dataclasses import dataclass
from typing import Literal

from tunedex import query
from tunedex.model.ids import TrackId
from tunedex.model.library import Library
from tunedex.model.playlist import Folder, Node, held
from tunedex.planning.errors import InvalidArgumentError
from tunedex.planning.model import NodeKind
from tunedex.planning.tree import PlacedNode, walk
from tunedex.query.browse import NodeView
from tunedex.store import Store

_SHARED = ("create", "rename", "move", "delete", "show")
COMMANDS: dict[NodeKind, tuple[str, ...]] = {
    "playlist": (*_SHARED, "add", "remove", "reorder"),
    "crate": (*_SHARED, "add", "remove"),
    "smartlist": (*_SHARED, "rules"),
    "folder": _SHARED,
}
"""The commands of each kind's group, which has the kind's name."""


@dataclass(frozen=True, slots=True)
class Found:
    """A node of the tree, as shown and as stored, with the tree it is in."""

    view: NodeView
    placed: PlacedNode
    library: Library

    @property
    def id(self) -> str:
        return self.view.id

    @property
    def node(self) -> Node:
        return self.placed.node

    @property
    def parent(self) -> str | None:
        """The id of the folder holding the node; ``None`` at the top."""
        return str(self.placed.ancestors[-1]) if self.placed.ancestors else None

    @property
    def entries(self) -> tuple[TrackId, ...]:
        return held(self.node)


def find(store: Store, ref: str) -> Found:
    """The node ``ref`` names, by id or path; ``UnknownPlaylistError`` when none does."""
    view = query.playlist_view(store, ref)
    library = store.load_library()
    placed = next(p for p in walk(library) if str(p.node.id) == view.id)
    return Found(view, placed, library)


def find_kind(store: Store, ref: str, kind: NodeKind, command: str) -> Found:
    """The node ``ref`` names, which must be a ``kind``; else an error naming the right
    command."""
    found = find(store, ref)
    if found.view.kind != kind:
        other = found.view.kind
        hint = (
            f"use tunedex {other} {command}"
            if command in COMMANDS[other]
            else f"tunedex {kind} {command} needs a {kind}"
        )
        raise InvalidArgumentError(f"{found.view.path} is a {other}: {hint}")
    return found


def folder_id(store: Store, ref: str | None) -> str | None:
    """The id of the folder ``ref`` names, or ``None`` for none; an error if it is not a
    folder."""
    if ref is None:
        return None
    found = find(store, ref)
    if found.view.kind != "folder":
        raise InvalidArgumentError(f"{found.view.path} is a {found.view.kind}, not a folder")
    return found.id


def children(library: Library, parent: str | None) -> list[Node]:
    """The nodes directly under the folder ``parent``, or at the top."""
    if parent is None:
        return list(library.playlists)
    node = next(p.node for p in walk(library) if str(p.node.id) == parent)
    assert isinstance(node, Folder)  # noqa: S101 - folder_id checked it
    return list(node.children)


Space = Literal["entry", "insert"]


def index(position: int, count: int, *, space: Space) -> int:
    """The 0-based index of a ``position`` counted from 1.

    ``entry`` positions name one of ``count`` items; ``insert`` positions may also be one
    past the last. Out of range is an error in 1-based terms.
    """
    last = count if space == "entry" else count + 1
    if not 1 <= position <= last:
        if last == 0:
            raise InvalidArgumentError(f"position {position} is out of range: there is none")
        raise InvalidArgumentError(f"position {position} is out of range (1 to {last})")
    return position - 1


def optional_index(position: int | None, count: int) -> int | None:
    return None if position is None else index(position, count, space="insert")
