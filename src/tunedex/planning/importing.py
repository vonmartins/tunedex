"""Importing a library read by an adapter into tunedex's library.

Tracks are matched by normalized path and merged three ways, with what the last import
from the same source read as the base. The source's playlists are copied into tunedex
once, each linked to the item it came from: later imports copy only items with no link,
and never change a copy.
"""

import dataclasses
import datetime
import os
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from tunedex.adapters.contract import Adapter, Capabilities, ReadOptions, ReadResult, path_keys
from tunedex.adapters.losses import TRACK_FIELDS, display_name
from tunedex.adapters.pathmap import PathMapping
from tunedex.model.encoding import to_json
from tunedex.model.ids import NodeId, TrackId, new_node_id
from tunedex.model.library import Library
from tunedex.model.playlist import Crate, Folder, Node, Playlist, held
from tunedex.model.track import FILE_TIMELINE, Track
from tunedex.model.unmapped import JSONValue
from tunedex.planning.diff import added_fields, diff_tracks
from tunedex.planning.model import (
    FieldChange,
    FieldConflict,
    NodeChange,
    TrackChange,
    TrackChangeKind,
)
from tunedex.planning.relocating import Progress, find_files, report
from tunedex.planning.selection import target_name
from tunedex.planning.tree import NodePath, kind_of
from tunedex.sources.merge import FieldDisagreement, merge_fields
from tunedex.store import Store
from tunedex.store.operations import (
    AddImportedTrack,
    CopyNodes,
    ImportOperation,
    JoinSourceItem,
    LinkNodes,
    RecordSourceValues,
    RegisterSource,
    UpdateImportedTrack,
)
from tunedex.timing.apply import found_elsewhere, legacy_offset, rebased, recorded
from tunedex.timing.convert import move_values
from tunedex.timing.report import TimingReport


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportPlan:
    source: str
    operations: tuple[ImportOperation, ...]
    tracks: tuple[TrackChange, ...]
    nodes: tuple[NodeChange, ...]
    conflicts: tuple[FieldConflict, ...]
    warnings: tuple[str, ...]
    rebased: int
    """Tracks whose merge base changed without any field change."""
    timing: TimingReport | None = None


def merged_fields(capabilities: Capabilities, *, updated: bool = False) -> tuple[str, ...]:
    """The fields an import from an adapter with ``capabilities`` merges.

    With ``updated``, only the fields an export writes to tracks the target has.
    """
    allowed = capabilities.fields_updated if updated else capabilities.track_fields
    fields = [name for name in TRACK_FIELDS if name in allowed]
    if capabilities.cue_kinds:
        fields.append("cues")
    if capabilities.beatgrid:
        fields.append("beatgrid")
    return tuple(fields)


def plan_import(
    store: Store,
    adapter: Adapter,
    location: str | os.PathLike[str],
    *,
    path_mapping: PathMapping | None = None,
    find_in: Path | None = None,
    progress: Progress | None = None,
    now: datetime.datetime,
) -> ImportPlan:
    """Plan importing what ``adapter`` reads at ``location``. Changes nothing.

    With ``find_in``, the source's tracks whose files are not on this computer are looked
    for there: the found ones are imported at their local path, the others are not.
    """
    location = Path(location).absolute()
    source = target_name(adapter.name, location)
    read = adapter.read(location, ReadOptions(path_mapping=path_mapping or PathMapping()))
    fields = merged_fields(adapter.capabilities)
    library_tracks = dict(store.load_library().tracks)
    existing = {t.path: t for t in library_tracks.values()}
    bases = store.source_values(source)

    links = store.source_links(source)
    linked_keys = {track_id: key for key, track_id in links.items()}
    merged_items, merged_paths = store.merged_items(source), store.merged_paths()
    local: dict[TrackId, Track] = {}
    skipped: set[TrackId] = set()
    joined: dict[TrackId, TrackId] = {}
    found_warnings: list[str] = []
    if find_in is not None:
        local, skipped, joined, found_warnings = _find_local(
            read.library,
            read.keys,
            links,
            library_tracks,
            existing,
            find_in,
            progress,
            merged=(merged_items, merged_paths),
        )

    # Tracks found at a local path are corrected for the file there, not the source's.
    corrections = dict(read.timing)
    if read.offsets is not None:
        for item, track in local.items():
            before = corrections.get(item)
            if before is not None:
                local[item], corrections[item] = found_elsewhere(track, before, read.offsets)
    imported = {item: c for item, c in corrections.items() if item not in skipped | joined.keys()}

    operations: list[ImportOperation] = []
    changes: list[TrackChange] = []
    conflicts: list[FieldConflict] = []
    warnings: list[str] = []
    rebased_count = 0
    stored_tracks = dict(library_tracks)
    timings = {track_id: recorded(found) for track_id, found in imported.items()}
    ids: dict[TrackId, TrackId] = {}  # id in the read library -> id in tunedex
    matched: set[TrackId] = set()
    into_kept: list[tuple[Track, Track, str | None, dict[str, JSONValue]]] = []

    def update(theirs: Track, mine: Track, key: str | None, values: dict[str, JSONValue]) -> None:
        nonlocal rebased_count
        if mine.id in matched:
            warnings.append(f"skipped {theirs.path}: another source item already matched it")
            return
        matched.add(mine.id)
        base = bases.get(mine.id)
        if mine.timeline != FILE_TIMELINE:
            # Times from before timing correction: on the file's timeline from now on.
            # The base moves with them when they are on this source's timeline.
            found = corrections.get(theirs.id)
            if mine.timeline == adapter.name and found is not None:
                offset = found.offset_us
                base = None if base is None else move_values(base, -offset)
            else:
                offset = legacy_offset(mine)
            mine = library_tracks[mine.id] = rebased(mine, offset)
        merged, disagreements = _merge(mine, base, theirs, fields, adapter.name)
        conflicts.extend(
            FieldConflict(
                track_id=mine.id,
                path=mine.path,
                name=display_name(mine),
                field=d.field,
                library_value=d.library_value,
                file_value=d.source_value,
            )
            for d in disagreements
        )
        stored = stored_tracks[mine.id]
        library_tracks[mine.id] = merged
        timing = timings.get(theirs.id)
        if merged != stored:
            operations.append(UpdateImportedTrack(merged, source, values, key, timing))
            # Compared on the same timeline, so rebasing times alone is no field change.
            if fields_changed := diff_tracks(mine, merged):
                changes.append(_change("updated", merged, fields_changed))
            else:
                rebased_count += 1
        elif bases.get(mine.id) != values or (key is not None and linked_keys.get(mine.id) != key):
            operations.append(RecordSourceValues(mine.id, source, values, key, timing))
            rebased_count += 1

    for theirs in sorted(read.library.tracks.values(), key=lambda t: t.path):
        if theirs.id in skipped:
            continue
        theirs = local.get(theirs.id, theirs)
        values = {name: to_json(getattr(theirs, name)) for name in fields}
        key = read.keys.get(theirs.id)
        # The item's earlier track first, so that a track whose path was fixed in tunedex
        # stays linked; then the track at the same path.
        linked = links.get(key) if key is not None else None
        mine = library_tracks.get(linked) if linked is not None else None
        mine = mine or existing.get(theirs.path)
        merged_into = (merged_items.get(key) if key is not None else None) or merged_paths.get(
            theirs.path
        )
        if mine is None and merged_into is not None and merged_into in library_tracks:
            into_kept.append((theirs, library_tracks[merged_into], key, values))
            continue
        if mine is None:
            operations.append(AddImportedTrack(theirs, source, values, key, timings.get(theirs.id)))
            changes.append(_change("added", theirs, added_fields(theirs)))
            ids[theirs.id] = theirs.id
            library_tracks[theirs.id] = theirs
            continue
        ids[theirs.id] = mine.id
        update(theirs, mine, key, values)

    # Items whose track was merged into another update it, unless an item of its own did.
    for theirs, kept, key, values in into_kept:
        ids[theirs.id] = kept.id
        if kept.id not in matched and kept.id not in linked_keys:
            update(theirs, library_tracks[kept.id], key, values)

    # Items that share their file with another item become part of its track.
    for item, kept in joined.items():
        into = ids.get(kept)
        if into is None:
            continue
        ids[item] = into
        joined_item = read.library.tracks[item]
        operations.append(
            JoinSourceItem(source, read.keys.get(item), joined_item.path_origin, into)
        )

    node_operations, nodes = _copy_new_nodes(store, source, adapter, read, ids, library_tracks)
    operations.extend(node_operations)
    if operations:
        operations.insert(0, RegisterSource(source, now))
    return ImportPlan(
        source=source,
        operations=tuple(operations),
        tracks=tuple(changes),
        nodes=nodes,
        conflicts=tuple(conflicts),
        warnings=(*read.warnings, *found_warnings, *warnings, *_missing_files(changes)),
        rebased=rebased_count,
        timing=TimingReport.of(imported.values()),
    )


def _find_local(
    read: Library,
    keys: Mapping[TrackId, str],
    links: Mapping[str, TrackId],
    library_tracks: Mapping[TrackId, Track],
    existing: Mapping[str, Track],
    folder: Path,
    progress: Progress | None,
    *,
    merged: tuple[Mapping[str, TrackId], Mapping[str, TrackId]] = ({}, {}),
) -> tuple[dict[TrackId, Track], set[TrackId], dict[TrackId, TrackId], list[str]]:
    """Local copies under ``folder`` of the read tracks that are nowhere else to be found.

    Returns the read tracks rewritten to their local paths, the ids of those not to be
    imported (not found, ambiguous or joined), the joined ones with the read track each
    was joined into, and the warnings.
    """
    lookups: list[Track] = []
    here: set[str] = set()
    for track in read.tracks.values():
        key = keys.get(track.id)
        linked = links.get(key) if key is not None else None
        if (linked is not None and linked in library_tracks) or track.path in existing:
            continue
        if (key is not None and key in merged[0]) or track.path in merged[1]:
            continue  # merged into another track: not looked for
        if Path(track.path_origin).exists():
            here.add(track.path)
        else:
            lookups.append(track)
    found = find_files(folder, lookups, exclude=here, progress=progress)
    local = {
        track_id: dataclasses.replace(track, path_origin=os.fspath(path))
        for track_id, (track, path, _normalized) in found.chosen.items()
    }
    skipped = {t.id for t in (*found.not_found, *found.ambiguous)}
    joined: dict[TrackId, TrackId] = {}
    joined_tracks: list[Track] = []
    entries = Counter(entry for _parent, _index, node in read.walk() for entry in held(node))
    for path, claimants in found.contested.values():
        kept, *others = sorted(claimants, key=lambda t: (-len(t.cues), -entries[t.id], t.path))
        local[kept.id] = dataclasses.replace(kept, path_origin=os.fspath(path))
        skipped.discard(kept.id)
        for other in others:
            joined[other.id] = kept.id
            joined_tracks.append(other)
    contested = {t.id for _path, claimants in found.contested.values() for t in claimants}
    ambiguous = [t for t in found.ambiguous if t.id not in contested]
    warnings = [
        *found.warnings,
        *report(found.not_found, f"source tracks are not under {folder} and are not imported"),
        *report(ambiguous, "source tracks match several files and are not imported"),
        *report(
            joined_tracks,
            "source items share a file with another item and were joined into it",
        ),
    ]
    return local, skipped, joined, warnings


def _missing_files(changes: list[TrackChange]) -> list[str]:
    """A warning for the added or updated tracks whose files are not on this computer."""
    missing = [c for c in changes if not Path(c.path).exists()]
    if not missing:
        return []
    examples = ", ".join(c.path for c in missing[:5])
    return [
        f"{len(missing)} imported tracks point to files that do not exist on this computer"
        f" (e.g. {examples}); they are imported anyway and can be relocated"
    ]


def _merge(
    mine: Track,
    base: Mapping[str, JSONValue] | None,
    theirs: Track,
    fields: tuple[str, ...],
    adapter: str,
) -> tuple[Track, list[FieldDisagreement]]:
    source_values = {name: getattr(theirs, name) for name in fields}
    changes, disagreements = merge_fields(
        mine, base, source_values, fields, lambda _name, value: to_json(value)
    )
    # The adapter's own unmapped data belongs to the source: it always follows it.
    unmapped = dict(mine.unmapped)
    if adapter in theirs.unmapped:
        unmapped[adapter] = theirs.unmapped[adapter]
    else:
        unmapped.pop(adapter, None)
    if unmapped != dict(mine.unmapped):
        changes["unmapped"] = unmapped
    merged = dataclasses.replace(mine, **changes) if changes else mine
    return merged, disagreements


def _change(
    kind: TrackChangeKind, track: Track, fields: tuple[FieldChange, ...] = ()
) -> TrackChange:
    return TrackChange(
        change=kind,
        track_id=track.id,
        path=track.path,
        name=display_name(track),
        fields=fields,
    )


def _copy_new_nodes(
    store: Store,
    source: str,
    adapter: Adapter,
    read: ReadResult,
    ids: Mapping[TrackId, TrackId],
    tracks: Mapping[TrackId, Track],
) -> tuple[list[ImportOperation], tuple[NodeChange, ...]]:
    """Copy the source's playlists, crates and folders that have no link yet.

    A copy goes into the copy of its read parent while that exists, or else into the
    source's folder, made when the source has none. Linked items, dismissed ones
    included, are left alone, and so are playlists tunedex exported there.
    """
    keys = {**path_keys(read.library.playlists), **read.node_keys}
    placed = {node.id: path for path, node in _nodes(tuple(store.children()))}
    info = store.source(source)
    root_id = None if info is None else info.root_node_id
    operations: list[ImportOperation] = []
    links: dict[str, NodeId | None] = dict(store.node_links(source))
    if not links and root_id is not None:
        root = store.get_node(root_id)
        if isinstance(root, Folder):
            adopted = adopt_folder(root, read.library, keys, adapter.name)
            if adopted:
                operations.append(LinkNodes(source, adopted))
                links.update(adopted)
    exported = set(store.sync_paths(source).values())

    def copy(node: Node, path: NodePath, new_links: dict[str, NodeId]) -> Node:
        node_id = new_node_id()
        new_links[keys[node.id]] = node_id
        if isinstance(node, Folder):
            children = tuple(
                copy(child, (*path, child.name), new_links)
                for child in node.children
                if keys[child.id] not in links and (*path, child.name) not in exported
            )
            return dataclasses.replace(node, id=node_id, children=children)
        if isinstance(node, Playlist):
            entries = tuple(ids[e] for e in node.entries if e in ids)  # skipped tracks drop out
            return dataclasses.replace(node, id=node_id, entries=entries)
        if isinstance(node, Crate):
            # Two source tracks joined into one would repeat it.
            tracks = tuple(dict.fromkeys(ids[t] for t in node.tracks if t in ids))
            return dataclasses.replace(node, id=node_id, tracks=tracks)
        return dataclasses.replace(node, id=node_id)

    new_folder: Folder | None = None
    if root_id is None or root_id not in placed:
        root_id = None
    placements: list[tuple[NodeId, Node]] = []
    new_links: dict[str, NodeId] = {}
    changes: list[NodeChange] = []

    def visit(children: tuple[Node, ...], parent: NodeId | None, path: NodePath) -> None:
        nonlocal new_folder, root_id
        for node in children:
            inner = (*path, node.name)
            key = keys[node.id]
            if key in links:
                if isinstance(node, Folder):
                    copy_id = links[key]
                    visit(node.children, copy_id if copy_id in placed else None, inner)
                continue
            if inner in exported:
                continue  # written there by an export of tunedex
            if parent is not None:
                target = parent
            elif root_id is not None:
                target = root_id
            else:
                new_folder = Folder(name=_free_name(store, adapter))
                target = root_id = new_folder.id
                placed[target] = (new_folder.name,)
            copied = copy(node, inner, new_links)
            placements.append((target, copied))
            changes.extend(_added(copied, placed[target], tracks))

    visit(read.library.playlists, None, ())
    if placements:
        operations.append(CopyNodes(source, tuple(placements), new_links, new_folder))
    if new_folder is not None:
        changes.insert(0, NodeChange(change="added", path=(new_folder.name,), kind="folder"))
    return operations, tuple(changes)


def _added(node: Node, parent: NodePath, tracks: Mapping[TrackId, Track]) -> list[NodeChange]:
    """A copied node and everything in it, as added node changes."""
    path = (*parent, node.name)
    entries = tuple(tracks[e].path for e in held(node) if e in tracks)
    changes = [NodeChange(change="added", path=path, kind=kind_of(node), entries_added=entries)]
    if isinstance(node, Folder):
        for child in node.children:
            changes.extend(_added(child, path, tracks))
    return changes


def adopt_folder(
    root: Folder, read: Library, keys: Mapping[NodeId, str], adapter: str
) -> dict[str, NodeId]:
    """Link the nodes of a source folder made before copies existed to the read items.

    A read node matches the node at the same path inside ``root`` of the same kind, or
    first, the node carrying the same id of the adapter in its unmapped data.
    """
    inside = list(_nodes(root.children))
    by_place = {(path, kind_of(node)): node.id for path, node in inside}
    by_item = {
        (kind_of(node), path[:-1], item): node.id
        for path, node in inside
        if (item := _item_id(node, adapter)) is not None
    }
    adopted: dict[str, NodeId] = {}
    taken: set[NodeId] = set()
    for path, node in _nodes(read.playlists):
        kind = kind_of(node)
        item = _item_id(node, adapter)
        found = by_item.get((kind, path[:-1], item)) if item is not None else None
        found = found or by_place.get((path, kind))
        if found is not None and found not in taken:
            adopted[keys[node.id]] = found
            taken.add(found)
    return adopted


def _nodes(nodes: tuple[Node, ...], parent: NodePath = ()) -> Iterator[tuple[NodePath, Node]]:
    """Every node in tree order, with its path of names."""
    for node in nodes:
        path = (*parent, node.name)
        yield path, node
        if isinstance(node, Folder):
            yield from _nodes(node.children, path)


def _item_id(node: Node, adapter: str) -> JSONValue:
    data = node.unmapped.get(adapter)
    return data.get("id") if isinstance(data, dict) else None


def _free_name(store: Store, adapter: Adapter) -> str:
    """The adapter's display name, numbered when another root node already uses it."""
    base: str = getattr(adapter, "display_name", adapter.name)
    taken = {node.name.casefold() for node in store.children()}
    name, counter = base, 2
    while name.casefold() in taken:
        name, counter = f"{base} ({counter})", counter + 1
    return name
