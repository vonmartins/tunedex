"""Changes to the library from scans, imports and relocations, applied atomically by the store.

Each operation carries the complete resulting values, so applying it needs no
recomputation.
"""

import datetime
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TypeAlias

from tunedex.model.enrich import EnrichState
from tunedex.model.ids import TrackId
from tunedex.model.playlist import Folder
from tunedex.model.track import Track
from tunedex.model.unmapped import JSONValue
from tunedex.store.file_state import FileState


@dataclass(frozen=True, slots=True)
class AddTrack:
    track: Track
    state: FileState


@dataclass(frozen=True, slots=True)
class UpdateTrack:
    """The file's tags changed: the stored track is replaced as a whole."""

    track: Track
    state: FileState


@dataclass(frozen=True, slots=True)
class MoveTrack:
    """The file moved: same track (id, cues, playlist entries), new path."""

    track: Track
    state: FileState
    old_path: str


@dataclass(frozen=True, slots=True)
class MarkMissing:
    track_id: TrackId


@dataclass(frozen=True, slots=True)
class MarkPresent:
    track_id: TrackId
    state: FileState


@dataclass(frozen=True, slots=True)
class RefreshState:
    """The file was touched but no field changed."""

    track_id: TrackId
    state: FileState


ScanOperation: TypeAlias = (
    AddTrack | UpdateTrack | MoveTrack | MarkMissing | MarkPresent | RefreshState
)


# Imports from adapters. ``values`` are the source's encoded field values: the merge
# base for the next import from the same source. ``item_key`` is the source's own id of
# the item, kept to link the track to it.


@dataclass(frozen=True, slots=True)
class RegisterSource:
    """Create or refresh the source row; applied before the other import operations."""

    source: str
    imported_at: datetime.datetime


@dataclass(frozen=True, slots=True)
class AddImportedTrack:
    track: Track
    source: str
    values: Mapping[str, JSONValue]
    item_key: str | None = None
    timing: Mapping[str, JSONValue] | None = None
    """The timing correction the read applied (see ``store.source_timing``)."""


@dataclass(frozen=True, slots=True)
class UpdateImportedTrack:
    """Merged values changed the track: the stored track is replaced as a whole."""

    track: Track
    source: str
    values: Mapping[str, JSONValue]
    item_key: str | None = None
    timing: Mapping[str, JSONValue] | None = None
    """The timing correction the read applied (see ``store.source_timing``)."""


@dataclass(frozen=True, slots=True)
class RecordSourceValues:
    """Only the merge base changed."""

    track_id: TrackId
    source: str
    values: Mapping[str, JSONValue]
    item_key: str | None = None
    timing: Mapping[str, JSONValue] | None = None
    """The timing correction the read applied (see ``store.source_timing``)."""


@dataclass(frozen=True, slots=True)
class RecordEnrichState:
    """Only the track's enrich state changed: its other fields and values stay."""

    track_id: TrackId
    state: EnrichState


@dataclass(frozen=True, slots=True)
class ReplaceSourceFolder:
    """Make the source's folder equal to ``folder``, keeping the ids of the nodes given.

    The folder is appended at the root when the source has none yet.
    """

    source: str
    folder: Folder


@dataclass(frozen=True, slots=True)
class JoinSourceItem:
    """A source item that shares its file with another item became part of ``into``.

    It is recorded as merged into ``into``, by ``item_key`` when it has one and by its
    normalized source ``path``.
    """

    source: str
    item_key: str | None
    path: str
    into: TrackId


ImportOperation: TypeAlias = (
    RegisterSource
    | AddImportedTrack
    | UpdateImportedTrack
    | RecordSourceValues
    | RecordEnrichState
    | ReplaceSourceFolder
    | JoinSourceItem
)


@dataclass(frozen=True, slots=True)
class RelocateTrack:
    """The track's file was found at another path; only the path changes."""

    track_id: TrackId
    path_origin: str


@dataclass(frozen=True, slots=True)
class EditTrack:
    """The track's fields were edited in tunedex (by fixes or rules); its path stays."""

    track: Track


@dataclass(frozen=True, slots=True)
class MergeTracks:
    """Duplicates merged into ``keeper``: they leave the library, it takes their place.

    ``keeper`` holds the merged values. The merged tracks' playlist entries become the
    keeper's, and their paths and source item links are remembered as merged into it.
    """

    keeper: Track
    merged: tuple[TrackId, ...]


@dataclass(frozen=True, slots=True)
class IgnoreDuplicates:
    """These tracks were marked as not duplicates of each other."""

    track_ids: frozenset[TrackId]


LibraryOperation: TypeAlias = (
    ScanOperation | ImportOperation | RelocateTrack | EditTrack | MergeTracks | IgnoreDuplicates
)
