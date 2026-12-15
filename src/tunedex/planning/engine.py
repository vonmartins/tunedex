"""The only write path: plan, confirm, check the target is unchanged, snapshot, write, restore.

Planning never writes. Applying takes a confirmation decision from the caller and
does nothing without it.
"""

import dataclasses
import datetime
import hashlib
import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from send2trash import send2trash

from tunedex import query
from tunedex.adapters.contract import Adapter, ReadOptions, WriteOptions, WritePlan, path_keys
from tunedex.adapters.losses import display_name
from tunedex.adapters.pathmap import PathMapping
from tunedex.enrich.service import Services
from tunedex.model.ids import NodeId
from tunedex.model.library import Library
from tunedex.model.paths import normalize_path
from tunedex.model.playlist import Folder
from tunedex.model.track import Track
from tunedex.planning.deduplicating import Decision, Group, GroupKey, find_duplicates, plan_merge
from tunedex.planning.diff import diff_export, diff_scan
from tunedex.planning.editing import check_edit, plan_edit
from tunedex.planning.enriching import Steps, plan_enrich
from tunedex.planning.errors import (
    ApplyFailedError,
    InvalidArgumentError,
    PlanError,
    StaleTargetError,
)
from tunedex.planning.exporting import export_bases, merge_export, target_paths
from tunedex.planning.fixing import plan_fix
from tunedex.planning.folders import inside, plan_folder_changes
from tunedex.planning.importing import adopt_folder, plan_import
from tunedex.planning.model import (
    LIBRARY_TARGET,
    RENAMES_TARGET,
    TAGS_TARGET,
    ApplyResult,
    ExportAction,
    FieldConflict,
    FileRename,
    LibraryAction,
    Plan,
    RenameAction,
    TagFile,
    TagWriteAction,
    TrashFile,
)
from tunedex.planning.organizing import (
    clean_roots,
    destination_folder,
    files_to_clean,
    plan_organize_moves,
)
from tunedex.planning.playlists import PlaylistOperation, edit_playlists
from tunedex.planning.relocating import Progress, plan_relocate
from tunedex.planning.renames import plan_renames
from tunedex.planning.render import file_size
from tunedex.planning.selection import covered, fingerprints, modified, resolve_paths, target_name
from tunedex.planning.shifting import check_shift, format_shift, plan_shift
from tunedex.planning.tagging import plan_write_tags
from tunedex.planning.writer import DirectoryTracker, WriteFile, write_atomically
from tunedex.renaming import (
    DEFAULT_PATH_PATTERN,
    DEFAULT_PATTERN,
    DEFAULT_UNSORTED,
    PathPattern,
    Pattern,
    PatternError,
    parse_path_pattern,
    parse_pattern,
    unsorted_problem,
)
from tunedex.rules.conditions import Condition
from tunedex.rules.ruleset import RuleSet
from tunedex.snapshots import SnapshotStore
from tunedex.snapshots.manifest import Rename
from tunedex.snapshots.moves import move_file, name_free, remove_empty
from tunedex.sources.folder_scan import quick_hash, scan_folder, scan_folders
from tunedex.store import FileState, Store, StoreError
from tunedex.store.operations import RefreshState, RelocateTrack, ReplacePlaylists
from tunedex.tagwrite.writer import write_tags
from tunedex.timing.apply import legacy_onto_file_timeline
from tunedex.timing.report import TimingReport

Confirm = Callable[[Plan], bool]
"""Asked with the plan before applying it; returns whether to go ahead."""
Trash = Callable[[str], None]
WriteTags = Callable[[Path, Mapping[str, str | None]], None]
WriteProgress = Callable[[int, int], None]
"""Told how many files were written out of how many."""


def assume_yes(plan: Plan) -> bool:
    """A confirmation that accepts every plan, for scripted use."""
    return True


class Engine:
    """Plans and applies changes to the library in ``store`` and to export targets."""

    def __init__(
        self,
        store: Store,
        snapshots: SnapshotStore,
        *,
        clock: Callable[[], datetime.datetime] | None = None,
        progress: Progress | None = None,
        _write_file: WriteFile = write_atomically,
        _trash: Trash | None = None,
        _write_tags: WriteTags = write_tags,
    ) -> None:
        """``progress`` is told how many files were seen while walking a folder."""
        self.store = store
        self.snapshots = snapshots
        self._progress = progress
        self._clock = clock or (lambda: datetime.datetime.now(datetime.UTC))
        self._write_file = _write_file
        self._trash = _trash or _send_to_trash
        self._write_tags = _write_tags

    # Planning

    def plan_scan(self, root: str | os.PathLike[str] | None = None) -> Plan:
        """Plan bringing the library in line with the music folder ``root``, or with
        every library folder when ``root`` is ``None``."""
        revision = self.store.revision()
        if root is None:
            folders = self.store.library_folders()
            if not folders:
                raise InvalidArgumentError(
                    "the library has no library folders: add one, or name a folder to scan"
                )
            scan = scan_folders(self.store, folders, clock=self._clock, progress=self._progress)
        else:
            scan = scan_folder(self.store, root, clock=self._clock, progress=self._progress)
        tracks, refreshed = diff_scan(self.store, scan)
        conflicts: list[FieldConflict] = []
        for conflict in scan.conflicts:
            track = self.store.get_track(conflict.track_id)
            conflicts.append(
                FieldConflict(
                    track_id=track.id,
                    path=track.path,
                    name=display_name(track),
                    field=conflict.field,
                    library_value=conflict.library_value,
                    file_value=conflict.file_value,
                )
            )
        return Plan(
            target=LIBRARY_TARGET,
            title=f"scan {scan.root}" if root is not None else "scan library folders",
            action=LibraryAction(operations=scan.operations, base_revision=revision),
            tracks=tracks,
            refreshed=refreshed,
            conflicts=tuple(conflicts),
            warnings=scan.warnings,
        )

    def plan_import(
        self,
        adapter: Adapter,
        location: str | os.PathLike[str],
        *,
        path_mapping: PathMapping | None = None,
        find_in: str | os.PathLike[str] | None = None,
    ) -> Plan:
        """Plan importing what ``adapter`` reads at ``location`` into the library.

        With ``find_in``, tracks whose files are not on this computer are looked for in
        that folder, and only the found ones are imported.
        """
        revision = self.store.revision()
        location = Path(location).absolute()
        folder = None if find_in is None else Path(find_in).absolute()
        if folder is not None and not folder.is_dir():
            raise PlanError(f"{folder} is not a folder")
        imported = plan_import(
            self.store,
            adapter,
            location,
            path_mapping=path_mapping,
            find_in=folder,
            progress=self._progress,
            now=self._clock(),
        )
        return Plan(
            target=LIBRARY_TARGET,
            title=f"import {adapter.name} from {location}",
            action=LibraryAction(operations=imported.operations, base_revision=revision),
            tracks=imported.tracks,
            nodes=imported.nodes,
            rebased=imported.rebased,
            conflicts=imported.conflicts,
            warnings=imported.warnings,
            timing=imported.timing,
        )

    def plan_fix(
        self,
        ruleset: RuleSet,
        under: str | os.PathLike[str] | None = None,
        *,
        selection: query.Selection | None = None,
    ) -> Plan:
        """Plan the edits that ``ruleset``'s fixes and rules make to the library's tracks.

        With ``selection`` or ``under``, only to the tracks they select.
        """
        revision = self.store.revision()
        tracks, chosen = self._selected(selection, under)
        fixed = plan_fix(ruleset, tracks)
        return Plan(
            target=LIBRARY_TARGET,
            title=f"fix tags{_scope(chosen, len(tracks))}",
            action=LibraryAction(operations=fixed.operations, base_revision=revision),
            tracks=fixed.tracks,
            warnings=fixed.warnings,
        )

    def plan_shift(
        self,
        offset_us: int,
        *,
        where: Sequence[Condition] = (),
        under: str | os.PathLike[str] | None = None,
        playlists: Sequence[str] = (),
        missing: bool = False,
        selection: query.Selection | None = None,
    ) -> Plan:
        """Plan moving the cue, loop and grid times of the selected tracks by ``offset_us``.

        Tracks are selected as the track list selects them, by ``selection`` and the
        other filters together; with no filter, all of them. Raises ``ValueError`` for a
        shift of zero or of more than a second either way.
        """
        check_shift(offset_us)
        revision = self.store.revision()
        chosen = dataclasses.replace(
            (selection or query.Selection()).within(under),
            where=(*(selection.where if selection else ()), *where),
            playlists=(*(selection.playlists if selection else ()), *playlists),
            missing=missing or (selection is not None and selection.missing),
        )
        tracks = query.select_tracks(self.store, chosen, library=self.store.load_library())
        shifted = plan_shift(tracks, offset_us)
        return Plan(
            target=LIBRARY_TARGET,
            title=f"shift times by {format_shift(offset_us)}",
            action=LibraryAction(operations=shifted.operations, base_revision=revision),
            tracks=shifted.tracks,
            warnings=shifted.warnings,
        )

    def plan_edit(
        self,
        selection: query.Selection,
        values: Mapping[str, Any] | None = None,
        *,
        add_tags: Sequence[str] = (),
        remove_tags: Sequence[str] = (),
    ) -> Plan:
        """Plan setting ``values`` and adding and removing tags on the selected tracks.

        The same values go to every track; ``None`` clears a field. An empty
        ``selection``, a field that cannot be edited, a value it does not take or an
        edit that changes nothing raises ``InvalidArgumentError`` naming the problem.
        Only the library changes, never the audio files.
        """
        edit = check_edit(values or {}, add_tags, remove_tags)
        if selection.empty:
            raise InvalidArgumentError("choose the tracks to edit; an edit never covers them all")
        revision = self.store.revision()
        tracks, _chosen = self._selected(selection, None)
        edited = plan_edit(edit, tracks)
        return Plan(
            target=LIBRARY_TARGET,
            title=f"edit {len(tracks)} track" + ("" if len(tracks) == 1 else "s"),
            action=LibraryAction(operations=edited.operations, base_revision=revision),
            tracks=edited.tracks,
        )

    def plan_playlists(self, operations: Sequence[PlaylistOperation]) -> Plan:
        """Plan ``operations`` on the playlist tree, run in order, as one library change.

        An operation that does not fit raises an error naming its index.
        """
        revision = self.store.revision()
        library = self.store.load_library()
        paths = {track_id: track.path for track_id, track in library.tracks.items()}
        edit = edit_playlists(library.playlists, operations, paths)
        count = len(operations)
        return Plan(
            target=LIBRARY_TARGET,
            title=f"edit playlists ({count} operation{'' if count == 1 else 's'})",
            action=LibraryAction(
                operations=(ReplacePlaylists(edit.nodes),) if edit.changes else (),
                base_revision=revision,
            ),
            nodes=edit.changes,
        )

    def plan_folders(
        self,
        add: Sequence[str | os.PathLike[str]] = (),
        remove: Sequence[str | os.PathLike[str]] = (),
        main: str | os.PathLike[str] | None = None,
    ) -> Plan:
        """Plan removing ``remove`` from the library folders, then adding ``add``, then
        making ``main`` the main folder."""
        revision = self.store.revision()
        operations, changes = plan_folder_changes(
            self.store.library_folders(),
            add,
            remove,
            current_main=self.store.main_library_folder(),
            main=main,
        )
        return Plan(
            target=LIBRARY_TARGET,
            title="library folders",
            action=LibraryAction(operations=operations, base_revision=revision),
            folders=changes,
        )

    def find_duplicates(self, under: str | os.PathLike[str] | None = None) -> tuple[Group, ...]:
        """The library's duplicate groups, each with its suggested track first. Read-only.

        With ``under``, only the groups with a track under that folder.
        """
        return find_duplicates(self.store, under)

    def plan_merge(
        self,
        decisions: Mapping[GroupKey, Decision] | None = None,
        *,
        keep_files: bool = False,
        under: str | os.PathLike[str] | None = None,
    ) -> Plan:
        """Plan merging each duplicate group into one track, trashing the others' files.

        ``decisions`` choose the track to keep, or skip or ignore a group; the other
        groups keep their suggested track. ``keep_files`` leaves every file in place.
        """
        revision = self.store.revision()
        merged = plan_merge(self.store, decisions, keep_files=keep_files, under=under)
        return Plan(
            target=LIBRARY_TARGET,
            title="merge duplicates",
            action=LibraryAction(
                operations=merged.operations, base_revision=revision, trash=merged.trash
            ),
            tracks=merged.tracks,
            warnings=merged.warnings,
        )

    def plan_relocate(self, folder: str | os.PathLike[str]) -> Plan:
        """Plan new paths under ``folder`` for the tracks whose files are not here."""
        folder = Path(folder).absolute()
        if not folder.is_dir():
            raise PlanError(f"{folder} is not a folder")
        revision = self.store.revision()
        relocation = plan_relocate(self.store, folder, progress=self._progress)
        return Plan(
            target=LIBRARY_TARGET,
            title=f"relocate tracks into {folder}",
            action=LibraryAction(operations=relocation.operations, base_revision=revision),
            tracks=relocation.tracks,
            warnings=relocation.warnings,
        )

    def plan_enrich(
        self,
        services: Services,
        *,
        under: str | os.PathLike[str] | None = None,
        selection: query.Selection | None = None,
        steps: Steps | None = None,
    ) -> Plan:
        """Plan tags from MusicBrainz for the tracks AcoustID recognizes by their sound.

        With ``selection`` or ``under``, only for the tracks they select. This is the
        only plan that uses the network, through ``services``.
        """
        revision = self.store.revision()
        tracks, chosen = self._selected(selection, under)
        enriched = plan_enrich(self.store, services, tracks, now=self._clock(), steps=steps)
        title = (
            f"enrich {chosen.under}"
            if chosen.only_under
            else f"enrich from MusicBrainz{_scope(chosen, len(tracks))}"
        )
        return Plan(
            target=LIBRARY_TARGET,
            title=title,
            action=LibraryAction(operations=enriched.operations, base_revision=revision),
            tracks=enriched.tracks,
            conflicts=enriched.conflicts,
            warnings=enriched.warnings,
        )

    def plan_export(
        self,
        adapter: Adapter,
        location: str | os.PathLike[str],
        *,
        playlists: Sequence[str] | None = None,
        modified_only: bool = False,
        path_mapping: PathMapping | None = None,
    ) -> Plan:
        """Plan writing the library's playlists to ``location``.

        By default every playlist is written. ``playlists`` selects nodes by path, and
        ``modified_only`` selects those changed since the last export to this target.
        """
        if playlists is not None and modified_only:
            raise PlanError("choose either selected playlists or modified ones, not both")
        location = Path(location).absolute()
        path_mapping = path_mapping or PathMapping()
        # Targets are read on the files' timeline, so the library is compared on it too.
        library = legacy_onto_file_timeline(self.store.load_library())
        target = target_name(adapter.name, location)
        capabilities = adapter.capabilities

        selection = None
        if playlists is not None:
            selection = resolve_paths(library, playlists)
        elif modified_only:
            selection = modified(library, capabilities, self.store.sync_state(target))

        current, read_warnings, node_keys = self._read_target(adapter, location, path_mapping)
        adopted = self._adopted(target, adapter, current, node_keys)
        bases = self.store.source_values(target) if capabilities.collection else {}
        # Only targets holding a collection have track data of their own to respect.
        merge = merge_export(
            library, current if capabilities.collection else Library(), bases, capabilities
        )
        if selection is not None and not selection:
            write_plan = WritePlan(adapter=adapter.name, location=location)
        else:
            links = {**self.store.node_links(target), **adopted}
            options = WriteOptions(
                path_mapping=path_mapping,
                selection=selection,
                node_links={node: key for key, node in links.items() if node is not None},
            )
            write_plan = adapter.plan_write(merge.library, location, options)
        view = write_plan.view
        if view is not None:
            # The view holds only what is written, already in the target's shape.
            nodes, tracks, untouched = diff_export(current, view, None, capabilities)
        else:
            nodes, tracks, untouched = diff_export(current, merge.library, selection, capabilities)
        written = covered(library, selection)
        return Plan(
            target=target,
            title=f"export {adapter.name} to {location}",
            action=ExportAction(
                adapter=adapter,
                write_plan=write_plan,
                fingerprints=fingerprints(library, capabilities, written),
                target_paths={} if view is None else target_paths(library, view),
                links={**adopted, **{key: node for node, key in write_plan.node_keys.items()}},
                source_values=(
                    export_bases(library, view, bases, merge, capabilities)
                    if view is not None and capabilities.collection
                    else {}
                ),
            ),
            tracks=tracks,
            nodes=nodes,
            untouched_nodes=untouched,
            losses=write_plan.losses,
            warnings=(*write_plan.warnings, *read_warnings),
            conflicts=merge.conflicts,
            timing=TimingReport.of(write_plan.timing.values()),
        )

    def plan_write_tags(
        self,
        under: str | os.PathLike[str] | None = None,
        *,
        selection: query.Selection | None = None,
    ) -> Plan:
        """Plan writing the library's values into the tags of the tracks' files.

        With ``selection`` or ``under``, only of the tracks they select. Files changed
        since the last scan, missing files and formats that are not written are skipped.
        """
        revision = self.store.revision()
        tracks, chosen = self._selected(selection, under)
        written = plan_write_tags(self.store, tracks)
        return Plan(
            target=TAGS_TARGET,
            title=f"write tags{_scope(chosen, len(tracks))}",
            action=TagWriteAction(files=written.files, base_revision=revision),
            tags=written.changes,
            warnings=written.warnings,
        )

    def plan_rename(
        self,
        pattern: Pattern | str | None = None,
        under: str | os.PathLike[str] | None = None,
        *,
        selection: query.Selection | None = None,
    ) -> Plan:
        """Plan renaming the tracks' files from ``pattern``, by default ``{artist} - {title}``.

        With ``selection`` or ``under``, only the files of the tracks they select. Files keep their
        folder and extension; names already taken are skipped, never overwritten.
        """
        try:
            chosen = (
                parse_pattern(pattern or DEFAULT_PATTERN)
                if not isinstance(pattern, Pattern)
                else pattern
            )
        except PatternError as error:
            raise PlanError(str(error)) from None
        revision = self.store.revision()
        tracks, selected = self._selected(selection, under)
        renamed = plan_renames(self.store, chosen, tracks)
        return Plan(
            target=RENAMES_TARGET,
            title=f"rename files{_scope(selected, len(tracks))} to {chosen.text}",
            action=RenameAction(renames=renamed.renames, base_revision=revision),
            tracks=renamed.changes,
            warnings=renamed.warnings,
        )

    def plan_organize(
        self,
        pattern: PathPattern | str | None = None,
        *,
        to: str | os.PathLike[str] | None = None,
        selection: query.Selection | None = None,
        under: str | os.PathLike[str] | None = None,
        clean: bool = False,
        unsorted: str = DEFAULT_UNSORTED,
    ) -> Plan:
        """Plan moving the tracks' files into ``to``, else the main library folder, at the
        paths ``pattern`` gives, by default ``{genre|Unsorted}/{artist} - {title}``.

        A track the pattern cannot name goes to the ``unsorted`` folder of the destination
        under its current file name; with ``unsorted`` empty it is skipped.

        With ``selection`` or ``under``, only the files of the tracks they select. With
        ``clean``, the other files of the library folders (or of ``under``) that are
        neither audio nor playlists go to the system trash.
        """
        try:
            chosen = (
                parse_path_pattern(pattern or DEFAULT_PATH_PATTERN)
                if not isinstance(pattern, PathPattern)
                else pattern
            )
        except PatternError as error:
            raise PlanError(str(error)) from None
        if problem := unsorted_problem(unsorted):
            raise PlanError(problem)
        revision = self.store.revision()
        destination, warnings = destination_folder(self.store, to)
        tracks, selected = self._selected(selection, under)
        moved = plan_organize_moves(self.store, chosen, tracks, destination, unsorted=unsorted)
        trash: list[TrashFile] = []
        if clean:
            home = [] if self.store.path is None else [self.store.path.parent]
            trash = files_to_clean(
                clean_roots(self.store, selected.under), skip=[*home, self.snapshots.root]
            )
            if trash:
                warnings.append(
                    "files moved to the system trash are not brought back by a snapshot"
                    " restore; take them back from the system trash"
                )
        warnings.extend(_across_drives(moved.renames))
        title = f"organize files{_scope(selected, len(tracks))} into {destination}"
        title += f" as {chosen.text}" + (", cleaning other files" if clean else "")
        return Plan(
            target=RENAMES_TARGET,
            title=title,
            action=RenameAction(
                renames=moved.renames,
                base_revision=revision,
                roots=tuple(self.store.library_folders()),
                trash=tuple(trash),
            ),
            tracks=moved.changes,
            warnings=(*warnings, *moved.warnings),
        )

    def _selected(
        self, selection: query.Selection | None, under: str | os.PathLike[str] | None
    ) -> tuple[list[Track], query.Selection]:
        """The tracks ``selection`` and ``under`` select together, and that selection."""
        chosen = (selection or query.Selection()).within(under)
        library = None if chosen.only_under or chosen.empty else self.store.load_library()
        return query.select_tracks(self.store, chosen, library=library), chosen

    def _adopted(
        self, target: str, adapter: Adapter, current: Library, keys: Mapping[NodeId, str]
    ) -> dict[str, NodeId]:
        """Links for the source folder of an earlier version, which has none yet."""
        source = self.store.source(target)
        if source is None or source.root_node_id is None or self.store.node_links(target):
            return {}
        root = self.store.get_node(source.root_node_id)
        if not isinstance(root, Folder):
            return {}
        return adopt_folder(root, current, keys, adapter.name)

    def _read_target(
        self, adapter: Adapter, location: Path, path_mapping: PathMapping
    ) -> tuple[Library, tuple[str, ...], dict[NodeId, str]]:
        """The target as it is, its warnings, and the keys of its playlists and folders."""
        if not adapter.detect(location).matches:
            return Library(), (), {}
        result = adapter.read(location, ReadOptions(path_mapping=path_mapping))
        warnings = tuple(f"reading the target: {w}" for w in result.warnings)
        keys = {**path_keys(result.library.playlists), **result.node_keys}
        return result.library, warnings, keys

    # Applying

    def apply(
        self, plan: Plan, confirm: Confirm, *, progress: WriteProgress | None = None
    ) -> ApplyResult:
        """Apply ``plan`` if ``confirm`` accepts it. Empty or declined plans write nothing.

        ``progress`` is told how many audio files were written, for tag writes.
        """
        if plan.empty:
            return ApplyResult(status="nothing")
        if not confirm(plan):
            return ApplyResult(status="declined")
        match plan.action:
            case LibraryAction():
                return self._apply_library(plan, plan.action)
            case ExportAction():
                return self._apply_export(plan, plan.action)
            case TagWriteAction():
                return self._apply_tags(plan, plan.action, progress)
            case RenameAction():
                return self._apply_renames(plan, plan.action)

    def _apply_library(self, plan: Plan, action: LibraryAction) -> ApplyResult:
        if self.store.revision() != action.base_revision:
            raise StaleTargetError("the library changed since the plan was made; plan again")
        database = self.store.path
        if database is None:
            raise PlanError("an in-memory library cannot be applied")
        snapshot = self.snapshots.create(plan.target, [database], reason=plan.title)
        try:
            self.store.apply_operations(action.operations, expected_revision=action.base_revision)
        except Exception as error:
            # The transaction was rolled back: the library is as it was.
            raise ApplyFailedError(plan.target, snapshot.id, restored=True, cause=error) from error
        # Audio files go only once the library is written; a file that cannot go stays.
        warnings = [w for file in action.trash if (w := self._trash_file(file)) is not None]
        return ApplyResult(
            status="applied",
            snapshot=snapshot.id,
            operations_applied=len(action.operations),
            files_trashed=len(action.trash) - len(warnings),
            warnings=tuple(warnings),
        )

    def _trash_file(self, file: TrashFile) -> str | None:
        """Move ``file`` to the trash; what went wrong, or ``None``."""
        try:
            stat = Path(file.path).stat()
        except OSError:
            return f"{file.path} was not moved to the trash: it is no longer there"
        if (stat.st_size, stat.st_mtime_ns) != (file.size, file.mtime_ns):
            return f"{file.path} was not moved to the trash: it changed since the plan was made"
        try:
            self._trash(file.path)
        except Exception as error:  # the file stays, and the user is told why
            return f"{file.path} was not moved to the trash ({error}); delete it yourself"
        return None

    def _apply_export(self, plan: Plan, action: ExportAction) -> ApplyResult:
        changes = action.write_plan.changes
        for change in changes:
            _check_unchanged(change.path, change.base_sha256)
        if action.write_plan.check is not None:
            action.write_plan.check()
        # Byte copies: the snapshot must hold exactly the content the plan was based on.
        snapshot = self.snapshots.create(
            plan.target, [c.path for c in changes], reason=plan.title, exact=True
        )
        # Close the window between the check and the snapshot: the copies must match too.
        for change, record in zip(changes, snapshot.files, strict=True):
            if record.sha256 != change.base_sha256:
                raise StaleTargetError(f"{change.path} changed since the plan was made")

        directories = DirectoryTracker()
        try:
            for change in changes:
                directories.ensure(change.path.parent)
                self._write_file(change.path, change.content)
        except BaseException as error:
            restored = self._restore(snapshot.id, plan.target, directories)
            if not isinstance(error, Exception):
                raise
            raise ApplyFailedError(
                plan.target, snapshot.id, restored=restored, cause=error
            ) from error

        warnings: tuple[str, ...] = ()
        try:
            self.store.record_sync(
                plan.target,
                action.fingerprints,
                self._clock(),
                target_paths=action.target_paths,
                source_values=action.source_values,
                links=action.links,
            )
        except StoreError as error:
            warnings = (f"the files were written but the sync state was not recorded ({error})",)
        return ApplyResult(
            status="applied", snapshot=snapshot.id, files_written=len(changes), warnings=warnings
        )

    def _apply_tags(
        self, plan: Plan, action: TagWriteAction, progress: WriteProgress | None
    ) -> ApplyResult:
        if self.store.revision() != action.base_revision:
            raise StaleTargetError("the library changed since the plan was made; plan again")
        for file in action.files:
            _check_file(file)
        snapshot = self.snapshots.create_tags(
            plan.target, [Path(f.path) for f in action.files], reason=plan.title
        )
        written: list[str] = []
        try:
            for file in action.files:
                _check_file(file)  # again, right before writing it
                self._write_tags(Path(file.path), file.fields)
                written.append(file.path)
                if progress is not None:
                    progress(len(written), len(action.files))
        except BaseException as error:
            restored = self._put_back(snapshot.id, plan.target, written)
            if not isinstance(error, Exception):
                raise
            raise ApplyFailedError(
                plan.target, snapshot.id, restored=restored, cause=error
            ) from error

        warnings: tuple[str, ...] = ()
        try:
            now = self._clock()
            states = [
                RefreshState(f.track_id, _state_after_write(state, f, now))
                for f in action.files
                if (state := self.store.file_state(f.track_id)) is not None
            ]
            self.store.apply_operations(states)
        except (OSError, StoreError) as error:
            warnings = (
                f"the tags were written but the library did not record it ({error});"
                " the next scan reads the files again",
            )
        return ApplyResult(
            status="applied",
            snapshot=snapshot.id,
            files_written=len(action.files),
            warnings=warnings,
        )

    def _apply_renames(self, plan: Plan, action: RenameAction) -> ApplyResult:
        if self.store.revision() != action.base_revision:
            raise StaleTargetError("the library changed since the plan was made; plan again")
        database = self.store.path
        if database is None:
            raise PlanError("an in-memory library cannot be applied")
        for rename in action.renames:
            _check_rename(rename)
        # The snapshot holds the library and the renames: restoring it undoes both.
        snapshot = self.snapshots.create(
            plan.target,
            [database],
            reason=plan.title,
            renames=[Rename(old=r.old, new=r.new) for r in action.renames],
        )
        done: list[FileRename] = []
        created: list[Path] = []
        try:
            for rename in action.renames:
                _check_rename(rename)  # again, right before renaming it
                created.extend(move_file(Path(rename.old), Path(rename.new)))
                done.append(rename)
            self.store.apply_operations(
                [RelocateTrack(r.track_id, r.new) for r in action.renames],
                expected_revision=action.base_revision,
            )
        except BaseException as error:
            # The library transaction was rolled back; only the files need their names back.
            restored = _rename_back(done)
            remove_empty(created)
            if not isinstance(error, Exception):
                raise
            raise ApplyFailedError(
                plan.target, snapshot.id, restored=restored, cause=error
            ) from error
        # Other files go only once the library is written; a file that cannot go stays.
        warnings = [w for file in action.trash if (w := self._trash_file(file)) is not None]
        left = [Path(r.old).parent for r in action.renames]
        left += [Path(f.path).parent for f in action.trash]
        _remove_emptied(left, action.roots)
        return ApplyResult(
            status="applied",
            snapshot=snapshot.id,
            operations_applied=len(action.renames),
            files_renamed=len(action.renames),
            files_trashed=len(action.trash) - len(warnings),
            warnings=tuple(warnings),
        )

    def _put_back(self, snapshot_id: str, target: str, paths: Sequence[str]) -> bool:
        try:
            self.snapshots.restore_files(self.snapshots.get(target, snapshot_id), set(paths))
        except Exception:
            return False
        return True

    def _restore(self, snapshot_id: str, target: str, directories: DirectoryTracker) -> bool:
        try:
            self.snapshots.restore(self.snapshots.get(target, snapshot_id))
        except Exception:
            return False
        directories.remove_empty()
        return True


def _send_to_trash(path: str) -> None:
    send2trash(path)  # looked up when called, so tests can replace it


def _check_file(file: TagFile) -> None:
    try:
        stat = Path(file.path).stat()
    except OSError:
        raise StaleTargetError(f"{file.path} is no longer there") from None
    if (stat.st_size, stat.st_mtime_ns) != (file.size, file.mtime_ns):
        raise StaleTargetError(f"{file.path} changed since the plan was made")


def _check_rename(rename: FileRename) -> None:
    old, new = Path(rename.old), Path(rename.new)
    if not old.is_file():
        raise StaleTargetError(f"{old} is no longer there")
    if not name_free(old, new):
        raise StaleTargetError(f"{new} was created since the plan was made")


def _remove_emptied(folders: Iterable[Path], roots: Sequence[str]) -> None:
    """Remove each of ``folders`` that is empty, and its parents while they are, inside
    the library folder that holds it: never that library folder, never outside one."""
    for start in sorted(set(folders), key=lambda f: len(f.parts), reverse=True):
        folder = start
        while True:
            normalized = normalize_path(os.fspath(folder))
            if not any(inside(normalized, root) and normalized != root for root in roots):
                break
            try:
                folder.rmdir()
            except OSError:
                break  # not empty, or already gone with an earlier one
            folder = folder.parent


def _rename_back(done: Sequence[FileRename]) -> bool:
    try:
        for rename in reversed(done):
            move_file(Path(rename.new), Path(rename.old))
    except OSError:
        return False
    return True


def _state_after_write(state: FileState, file: TagFile, now: datetime.datetime) -> FileState:
    """The state of a file just written: a scan sees it unchanged.

    The merge base stays the values last scanned. Once the write is undone, the next
    scan then finds the file's old values where it read them before, and leaves the
    library's values alone.
    """
    path = Path(file.path)
    stat = path.stat()
    return dataclasses.replace(
        state,
        size=stat.st_size,
        mtime_ns=stat.st_mtime_ns,
        quick_hash=quick_hash(path, stat.st_size),
        scanned_at=now,
        missing=False,
    )


def _check_unchanged(path: Path, base_sha256: str | None) -> None:
    if base_sha256 is None:
        if path.exists():
            raise StaleTargetError(f"{path} was created since the plan was made")
        return
    try:
        with path.open("rb") as file:
            current = hashlib.file_digest(file, "sha256").hexdigest()
    except FileNotFoundError:
        raise StaleTargetError(f"{path} was deleted since the plan was made") from None
    if current != base_sha256:
        raise StaleTargetError(f"{path} changed since the plan was made")


def _across_drives(renames: Sequence[FileRename]) -> list[str]:
    """A warning saying how much moves to another drive, where files are copied."""
    count, size = 0, 0
    for rename in renames:
        old = Path(rename.old)
        try:
            stat = old.stat()
        except OSError:
            continue
        if stat.st_dev != _device(Path(rename.new).parent):
            count += 1
            size += stat.st_size
    if not count:
        return []
    files = "file" if count == 1 else "files"
    return [
        f"{count} {files} ({file_size(size)}) move to another drive: each is copied and"
        " checked before the original is removed"
    ]


def _device(folder: Path) -> int | None:
    """The device of ``folder``, or of its nearest existing parent."""
    for candidate in (folder, *folder.parents):
        try:
            return candidate.stat().st_dev
        except OSError:
            continue
    return None


def _scope(selection: query.Selection, count: int) -> str:
    """How a plan's title names what it covers: nothing for every track."""
    if selection.empty:
        return ""
    if selection.only_under:
        return f" under {selection.under}"
    return f" of {count} track" if count == 1 else f" of {count} tracks"
