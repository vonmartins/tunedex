"""The protocol's methods: reads on the main thread, plans and applies on the worker."""

import contextlib
import decimal
import threading
import uuid
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from tunedex import query, waveform
from tunedex.adapters.contract import Adapter
from tunedex.adapters.m3u import M3UAdapter
from tunedex.adapters.mixxx import MixxxAdapter
from tunedex.adapters.mixxx.location import default_mixxx_location, mixxx_database
from tunedex.adapters.mixxx.reader import database_path
from tunedex.adapters.rekordbox import RekordboxAdapter
from tunedex.artwork import ArtworkCache
from tunedex.enrich.cache import Cache
from tunedex.enrich.service import Services
from tunedex.home import Home
from tunedex.model.errors import ValidationError
from tunedex.model.ids import TrackId
from tunedex.model.library import Library
from tunedex.model.paths import normalize_path
from tunedex.model.playlist import Rule
from tunedex.model.track import Track
from tunedex.model.unmapped import JSONValue
from tunedex.planning import ApplyResult, Engine, Plan, to_json
from tunedex.planning.deduplicating import Decision, Group, GroupKey, find_duplicates
from tunedex.planning.engine import WriteProgress
from tunedex.planning.organizing import chosen_pattern, chosen_unsorted
from tunedex.planning.playlists import (
    Add,
    Create,
    Delete,
    Move,
    PlaylistOperation,
    Remove,
    Rename,
    Reorder,
    RuleSpec,
    SetRules,
)
from tunedex.planning.render import apply_result_json
from tunedex.query import documents
from tunedex.renaming import DEFAULT_PATTERN, Pattern, PatternError, parse_pattern
from tunedex.rpc.plans import PlanRegistry, RestorePlan
from tunedex.rpc.protocol import failure
from tunedex.rules import ruleset as rulesets
from tunedex.snapshots import Snapshot
from tunedex.snapshots import documents as snapshot_documents
from tunedex.sources.beets import BeetsSource
from tunedex.sources.beets.location import (
    beets_library,
    default_beets_library,
    default_music_dir,
)
from tunedex.store import NotFoundError, Store, StoreError

Params = dict[str, Any]
DEFAULT_LIMIT = 500
MAX_LIMIT = 5000


# Paths given by clients, read as the command line reads its arguments.


def _file(text: str) -> Path:
    return Path(text).expanduser().absolute()


def _folder(text: str) -> Path:
    path = Path(text).expanduser()
    if not path.exists():
        raise failure("not_found", f"{text} does not exist")
    if not path.is_dir():
        raise failure("invalid_argument", f"{text} is not a directory")
    return path.absolute()


def _optional_folder(params: Params, name: str) -> Path | None:
    value = params.get(name)
    return None if value is None else _folder(value)


def _track_ref(text: str) -> str:
    """A track id as given, or a file path read as the command line reads it."""
    try:
        uuid.UUID(text)
    except ValueError:
        return str(_file(text))
    return text


def _selection(params: Params) -> query.Selection:
    """The track filters in ``params``, as ``library.tracks`` and the track plans take them."""
    tracks: list[str] | None = params.get("tracks")
    return query.Selection(
        tracks=None if tracks is None else tuple(_track_ref(ref) for ref in tracks),
        where=tuple(query.parse_where(text) for text in params.get("where", [])),
        any_of=tuple(query.parse_where(text) for text in params.get("any", [])),
        search=params.get("search"),
        under=_optional_folder(params, "under"),
        playlists=tuple(params.get("playlists", [])),
        sources=tuple(params.get("sources", [])),
        missing=params.get("missing", False),
    )


# Reads


class Reader:
    """The read lane: a read-only view of the library, reopened when the file changes.

    Reads run on the main thread inside ``locked``. The worker uses ``paused`` to close
    the connection while it replaces the library file, which reads then wait for.
    """

    def __init__(self, home: Home) -> None:
        self.home = home
        self.artwork = ArtworkCache(home.artwork_folder)
        self._lock = threading.Lock()
        self._store: Store | None = None
        self._identity: tuple[int, int] | None = None
        self._library: tuple[int, Library] | None = None

    def store(self) -> Store:
        """The library as it is now; an empty in-memory library when the home has none.

        A file that cannot be opened yet, such as a library being created by the first
        apply, reads as the store served before (empty at first) until a later read.
        """
        identity = _identity(self.home.database)
        if self._store is not None and identity == self._identity:
            return self._store
        if identity is None:
            opened = Store.open(":memory:")
        else:
            try:
                opened = Store.open_read_only(self.home.database, check_same_thread=False)
            except StoreError:
                if self._store is None:
                    self._store = Store.open(":memory:")
                    self._identity = None
                return self._store
        self.close_store()
        self._store, self._identity, self._library = opened, identity, None
        return self._store

    def library(self) -> Library:
        """The whole library, loaded again only when its revision changed."""
        store = self.store()
        revision = store.revision()
        if self._library is None or self._library[0] != revision:
            self._library = (revision, store.load_library())
        return self._library[1]

    @contextlib.contextmanager
    def locked(self) -> Generator[None]:
        """Hold off ``paused`` while a read runs."""
        with self._lock:
            yield

    @contextlib.contextmanager
    def paused(self) -> Generator[None]:
        """No connection to the library file until the block ends; reads wait meanwhile.

        Called from the worker thread. An in-memory store, for a home without a library
        file, stays: the next read replaces it once the file exists.
        """
        with self._lock:
            if self._identity is not None:
                self.close_store()
            yield

    def track(self, ref: str) -> Track:
        """The track whose id or path is ``ref``, from any thread."""
        with self._lock:
            return _track(self.store(), ref)

    def close_store(self) -> None:
        if self._store is not None:
            self._store.close()
            self._store = None
            self._identity = None

    def close(self) -> None:
        self.close_store()
        self.artwork.close()


def _identity(path: Path) -> tuple[int, int] | None:
    """The file's device and inode: a restored snapshot replaces the file with another."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_dev, stat.st_ino


def library_status(reader: Reader, params: Params) -> JSONValue:
    summary = query.status(reader.store(), reader.home.snapshots)
    return documents.status_document(reader.home.path, reader.home.exists, summary)


def library_revision(reader: Reader, params: Params) -> JSONValue:
    return {"revision": reader.store().revision()}


def library_playlists(reader: Reader, params: Params) -> JSONValue:
    return documents.playlists_document(query.playlist_tree(reader.store()))


def library_playlist(reader: Reader, params: Params) -> JSONValue:
    return documents.playlist_document(query.playlist_view(reader.store(), params["playlist"]))


def library_tracks(reader: Reader, params: Params) -> JSONValue:
    sort = params.get("sort")
    offset: int = params.get("offset", 0)
    chosen = _selection(params)
    page = query.select_page(
        reader.store(),
        tracks=chosen.tracks,
        where=chosen.where,
        any_of=chosen.any_of,
        search=chosen.search,
        under=chosen.under,
        playlists=chosen.playlists,
        sources=chosen.sources,
        missing=chosen.missing,
        sort=None if sort is None else query.Sort(sort["field"], sort.get("descending", False)),
        offset=offset,
        limit=params.get("limit", DEFAULT_LIMIT),
        library=reader.library(),
    )
    document = documents.tracks_document(page.tracks, page.positions)
    return {**document, "total": page.total, "duration_us": page.duration_us, "offset": offset}


def _track(store: Store, ref: str) -> Track:
    """The track whose id or path is ``ref``, also as a path relative to the working folder."""
    try:
        return query.find_track(store, ref)
    except NotFoundError:
        try:
            return query.find_track(store, str(_file(ref)))
        except NotFoundError:
            raise NotFoundError(f"no track has the id or path {ref}") from None


def library_track(reader: Reader, params: Params) -> JSONValue:
    store = reader.store()
    track = _track(store, params["track"])
    return documents.track_document(query.track_view(store, str(track.id)))


def library_values(reader: Reader, params: Params) -> JSONValue:
    found = query.field_values(
        reader.store(), params["field"], _selection(params), limit=params.get("limit")
    )
    return documents.values_document(found)


def library_folders(reader: Reader, params: Params) -> JSONValue:
    return documents.folders_document(query.library_folders(reader.store()))


def library_dupes(reader: Reader, params: Params) -> JSONValue:
    groups = find_duplicates(reader.store(), _optional_folder(params, "under"))
    return documents.dupes_document(groups)


def library_locations(reader: Reader, params: Params) -> JSONValue:
    mixxx = database_path(default_mixxx_location())
    beets = default_beets_library()
    listed: list[JSONValue] = [
        _location("mixxx", mixxx, mixxx, found=MixxxAdapter().detect(mixxx).matches),
        _location("rekordbox", None, None, found=False),
        _location("beets", beets, None, found=BeetsSource().detect(beets).matches),
        _location("m3u", None, None, found=False),
    ]
    return {"locations": listed}


def _location(
    name: str, read: Path | None, written: Path | None, *, found: bool
) -> dict[str, JSONValue]:
    """Where plans of the app ``name`` read and write when no location is given."""

    def shown(path: Path | None) -> str | None:
        return None if path is None else normalize_path(str(path.absolute()))

    return {"name": name, "import": shown(read), "export": shown(written), "found": found}


def library_snapshots(reader: Reader, params: Params) -> JSONValue:
    store = reader.home.snapshots
    target: str | None = params.get("target")
    targets = [target] if target else store.targets()
    return snapshot_documents.snapshots_document(s for name in targets for s in store.list(name))


def track_artwork(reader: Reader, params: Params) -> JSONValue:
    track = _track(reader.store(), params["track"])
    cover = reader.artwork.cover(track.path_origin)
    if cover is None:
        return {"path": None, "media_type": None, "width": None, "height": None}
    return {
        "path": str(cover.path),
        "media_type": cover.media_type,
        "width": cover.width,
        "height": cover.height,
    }


# Work: plans and applies


FolderProgress = Callable[[Path, int], None]
Steps = Callable[[int, int], None]


@dataclass
class Work:
    """What a plan or an apply request runs with, on the worker thread."""

    home: Home
    plans: PlanRegistry
    services: Callable[[Cache], Services]
    folder_progress: FolderProgress
    steps: Steps
    written: WriteProgress
    reads_paused: Callable[[], contextlib.AbstractContextManager[None]]
    find_track: Callable[[str], Track]

    @contextlib.contextmanager
    def engine(self) -> Generator[Engine]:
        with self.home.engine(progress=self.folder_progress) as engine:
            yield engine

    def keep(self, plan: Plan) -> JSONValue:
        return {"plan_id": self.plans.add(plan), "plan": to_json(plan)}

    def keep_restore(self, snapshot: Snapshot) -> JSONValue:
        plan_id = self.plans.add(RestorePlan(snapshot.target, snapshot.id))
        return {"plan_id": plan_id, "restore": snapshot_documents.restore_document(snapshot)}


def plan_scan(work: Work, params: Params) -> JSONValue:
    folder = _optional_folder(params, "folder")
    with work.engine() as engine:
        return work.keep(engine.plan_scan(folder))


def plan_folders(work: Work, params: Params) -> JSONValue:
    add = [_folder(text) for text in params.get("add", [])]
    remove = [_file(text) for text in params.get("remove", [])]
    main = params.get("main")
    with work.engine() as engine:
        plan = engine.plan_folders(
            add=add, remove=remove, main=None if main is None else _file(main)
        )
        return work.keep(plan)


def plan_import(work: Work, params: Params) -> JSONValue:
    source: str = params["source"]
    location: str | None = params.get("location")
    find_in = _optional_folder(params, "find_in")
    adapter: Adapter
    if source == "mixxx":
        adapter = MixxxAdapter()
        path = mixxx_database(adapter, None if location is None else _file(location))
    elif source == "rekordbox":
        if location is None:
            raise failure("invalid_argument", "a Rekordbox import needs the XML's location")
        adapter = RekordboxAdapter()
        path = _file(location)
        if not path.exists():
            raise failure("not_found", f"{location} does not exist")
        detection = adapter.detect(path)
        if not detection.matches:
            raise failure(
                "invalid_argument", f"{location} is not a Rekordbox XML export: {detection.reason}"
            )
    else:
        music_dir: str | None = params.get("music_dir")
        adapter = BeetsSource(
            music_dir=default_music_dir() if music_dir is None else _file(music_dir)
        )
        path = beets_library(adapter, None if location is None else _file(location))
    with work.engine() as engine:
        return work.keep(engine.plan_import(adapter, path, find_in=find_in))


def plan_fix(work: Work, params: Params) -> JSONValue:
    selection = _selection(params)
    rules: str | None = params.get("rules")
    path = _file(rules) if rules else work.home.rules_file
    chosen = rulesets.load(path) if rules or path.exists() else rulesets.defaults()
    only: list[str] | None = params.get("only")
    if only:
        chosen = chosen.only(name.strip() for value in only for name in value.split(","))
    with work.engine() as engine:
        return work.keep(engine.plan_fix(chosen, selection=selection))


def plan_shift(work: Work, params: Params) -> JSONValue:
    offset_us = _shift_us(params["ms"])
    selection = _selection(params)
    with work.engine() as engine:
        return work.keep(engine.plan_shift(offset_us, selection=selection))


def _shift_us(ms: float) -> int:
    """``ms`` in microseconds; zero and amounts finer than a microsecond are refused."""
    micro = decimal.Decimal(repr(ms)) * 1000
    if micro != micro.to_integral_value():
        raise failure("invalid_argument", f"{ms} ms has more than three decimals")
    if micro == 0:
        raise failure("invalid_argument", "the shift must not be zero")
    return int(micro)


Answer = Decision | Literal["keep"]


def plan_merge(work: Work, params: Params) -> JSONValue:
    folder = _optional_folder(params, "under")
    answers: list[tuple[str, Answer]] = []
    for name in ("keep", "skip", "ignore"):
        answer = cast("Answer", name)
        for path in cast("list[str]", params.get(name, [])):
            answers.append((normalize_path(str(_file(path))), answer))
    with work.engine() as engine:
        decisions = _decided(engine.find_duplicates(under=folder), answers)
        plan = engine.plan_merge(
            decisions, keep_files=params.get("keep_files", False), under=folder
        )
        return work.keep(plan)


def _decided(
    groups: Sequence[Group], answers: Sequence[tuple[str, Answer]]
) -> dict[GroupKey, Decision]:
    """The decisions that keep, skip and ignore give, by group, as ``tunedex dupes`` does."""
    decisions: dict[GroupKey, Decision] = {}
    for path, answer in answers:
        found = [(g, c) for g in groups for c in g.copies if c.track.path == path]
        if not found:
            raise failure("not_found", f"{path} is in no group of duplicates")
        group, copy = found[0]
        decision: Decision = copy.track.id if answer == "keep" else answer
        if decisions.get(group.key, decision) != decision:
            raise failure("invalid_argument", f"the group {group.name!r} has two different answers")
        decisions[group.key] = decision
    return decisions


def plan_relocate(work: Work, params: Params) -> JSONValue:
    folder = _folder(params["folder"])
    with work.engine() as engine:
        return work.keep(engine.plan_relocate(folder))


def plan_enrich(work: Work, params: Params) -> JSONValue:
    selection = _selection(params)
    # A home without a library has nothing to enrich: do not create one for the cache.
    cache_path = work.home.cache_file if work.home.exists else None
    with (
        Cache(cache_path, refresh=params.get("refresh", False)) as cache,
        work.engine() as engine,
    ):
        plan = engine.plan_enrich(work.services(cache), selection=selection, steps=work.steps)
        return work.keep(plan)


def plan_export(work: Work, params: Params) -> JSONValue:
    target: str = params["target"]
    playlists: list[str] | None = params.get("playlists") or None
    modified: bool = params.get("modified_only", False)
    if playlists and modified:
        raise failure("invalid_argument", "playlists and modified_only cannot be combined")
    location: str | None = params.get("location")
    adapter: Adapter
    if target == "m3u":
        if location is None:
            raise failure("invalid_argument", "an M3U export needs a folder")
        adapter = M3UAdapter(relative_paths=params.get("relative_paths", False))
        path = _file(location)
    else:
        adapter = MixxxAdapter()
        path = mixxx_database(adapter, None if location is None else _file(location))
    with work.engine() as engine:
        plan = engine.plan_export(adapter, path, playlists=playlists, modified_only=modified)
        return work.keep(plan)


def plan_write_tags(work: Work, params: Params) -> JSONValue:
    selection = _selection(params)
    with work.engine() as engine:
        return work.keep(engine.plan_write_tags(selection=selection))


def plan_rename(work: Work, params: Params) -> JSONValue:
    selection = _selection(params)
    chosen = _pattern(work.home, params.get("pattern"))
    with work.engine() as engine:
        return work.keep(engine.plan_rename(chosen, selection=selection))


def plan_organize(work: Work, params: Params) -> JSONValue:
    selection = _selection(params)
    to = _optional_folder(params, "to")
    chosen = chosen_pattern(params.get("pattern"), work.home.rules_file)
    unsorted = chosen_unsorted(params.get("unsorted"), work.home.rules_file)
    with work.engine() as engine:
        plan = engine.plan_organize(
            chosen,
            to=to,
            selection=selection,
            clean=params.get("clean", False),
            unsorted=unsorted,
        )
        return work.keep(plan)


def plan_edit(work: Work, params: Params) -> JSONValue:
    selection = _selection(params)
    with work.engine() as engine:
        plan = engine.plan_edit(
            selection,
            params.get("set", {}),
            add_tags=params.get("add_tags", []),
            remove_tags=params.get("remove_tags", []),
        )
        return work.keep(plan)


_OPERATION_FIELDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    # op: (required fields, optional fields)
    "create": (("kind", "name"), ("parent", "position", "match", "rules")),
    "add": (("playlist", "tracks"), ("position", "unique")),
    "remove": (("playlist",), ("positions", "tracks")),
    "reorder": (("playlist", "positions", "to"), ()),
    "rename": (("node", "name"), ()),
    "move": (("node",), ("parent", "position")),
    "delete": (("node",), ()),
    "rules": (("smartlist", "rules"), ("match",)),
}


def _playlist_operation(store: Store, index: int, item: Params) -> PlaylistOperation:
    op: str = item["op"]
    required, optional = _OPERATION_FIELDS[op]
    for name in required:
        if name not in item:
            raise failure("invalid_argument", f"operation {index}: {op} needs {name}")
    for name in item:
        if name != "op" and name not in required + optional:
            raise failure("invalid_argument", f"operation {index}: {op} does not take {name}")
    match op:
        case "create":
            return Create(
                kind=item["kind"],
                name=item["name"],
                parent=item.get("parent"),
                position=item.get("position"),
                match=item.get("match"),
                rules=_rule_specs(index, item.get("rules", [])),
            )
        case "add":
            return Add(
                playlist=item["playlist"],
                tracks=_operation_tracks(store, index, item["tracks"]),
                position=item.get("position"),
                unique=item.get("unique", False),
            )
        case "remove":
            if ("positions" in item) == ("tracks" in item):
                raise failure(
                    "invalid_argument",
                    f"operation {index}: remove needs either positions or tracks",
                )
            return Remove(
                playlist=item["playlist"],
                positions=tuple(item.get("positions", ())),
                tracks=_operation_tracks(store, index, item.get("tracks", [])),
            )
        case "reorder":
            return Reorder(
                playlist=item["playlist"], positions=tuple(item["positions"]), to=item["to"]
            )
        case "rename":
            return Rename(node=item["node"], name=item["name"])
        case "move":
            return Move(node=item["node"], parent=item.get("parent"), position=item.get("position"))
        case "delete":
            return Delete(node=item["node"])
        case _:
            return SetRules(
                smartlist=item["smartlist"],
                rules=_rule_specs(index, item["rules"]),
                match=item.get("match"),
            )


def _operation_tracks(store: Store, index: int, refs: list[str]) -> tuple[TrackId, ...]:
    tracks: list[TrackId] = []
    for ref in refs:
        try:
            tracks.append(_track(store, ref).id)
        except NotFoundError as error:
            raise NotFoundError(f"operation {index}: {error}") from None
    return tuple(tracks)


def _rule_specs(index: int, items: list[Any]) -> tuple[RuleSpec, ...]:
    specs: list[RuleSpec] = []
    for item in items:
        if isinstance(item, str):
            specs.append(item)
            continue
        try:
            specs.append(
                Rule(field=item["field"], operator=item["op"], values=tuple(item.get("values", [])))
            )
        except (KeyError, ValidationError) as error:
            raise failure(
                "invalid_argument",
                f"operation {index}: a rule needs field, op and values ({error})",
            ) from None
    return tuple(specs)


def plan_playlists(work: Work, params: Params) -> JSONValue:
    with work.engine() as engine:
        operations = [
            _playlist_operation(engine.store, index, item)
            for index, item in enumerate(params["operations"])
        ]
        return work.keep(engine.plan_playlists(operations))


def _pattern(home: Home, pattern: str | None) -> Pattern:
    """The given pattern, else the rules file's rename pattern, else the default."""
    if pattern is not None:
        try:
            return parse_pattern(pattern)
        except PatternError as error:
            raise failure("plan_error", str(error)) from None
    configured = rulesets.load(home.rules_file).rename if home.rules_file.exists() else None
    return configured or parse_pattern(DEFAULT_PATTERN)


def plan_restore(work: Work, params: Params) -> JSONValue:
    return work.keep_restore(work.home.snapshots.get(params["target"], params["snapshot"]))


def plan_apply(work: Work, params: Params) -> JSONValue:
    plan_id: str = params["plan_id"]
    if params.get("confirm") is not True:
        raise failure("needs_confirmation", "applying a plan needs confirm: true")
    plan = work.plans.pop(plan_id)
    if plan is None:
        raise failure("unknown_plan", f"no plan has the id {plan_id}: plan again")
    if isinstance(plan, RestorePlan):
        return _restore(work, plan)
    with work.engine() as engine:
        result: ApplyResult = work.home.apply(engine, plan, progress=work.written)
    return apply_result_json(result)


def _restore(work: Work, plan: RestorePlan) -> JSONValue:
    """Restore the planned snapshot, as ``tunedex snapshot restore --apply`` does."""
    snapshots = work.home.snapshots
    snapshot = snapshots.get(plan.target, plan.snapshot)  # it may have been pruned since
    database = normalize_path(str(work.home.database))
    holds_library = any(normalize_path(r.path) == database for r in snapshot.files)
    pause = work.reads_paused() if holds_library else contextlib.nullcontext()
    with pause:
        restored = snapshots.restore(snapshot)
    result = ApplyResult(
        status="applied",
        snapshot=restored.pre_restore.id,
        files_written=len(snapshot.files),
        files_renamed=len(snapshot.renames),
    )
    return apply_result_json(result)


def track_waveform(work: Work, params: Params) -> JSONValue:
    # Imported here: the module needs the optional waveform dependencies.
    from tunedex.waveform.cache import WaveformCache

    track = work.find_track(params["track"])
    found = WaveformCache(work.home.waveform_folder).waveform(track.path_origin, params["kind"])
    if found is None:
        return {"path": None, "bins": 0, "bins_per_second": None, "duration_us": None}
    return {
        "path": str(found.path),
        "bins": found.bins,
        "bins_per_second": found.bins_per_second,
        "duration_us": found.duration_us,
    }


READS: dict[str, Callable[[Reader, Params], JSONValue]] = {
    "library.status": library_status,
    "library.revision": library_revision,
    "library.playlists": library_playlists,
    "library.tracks": library_tracks,
    "library.track": library_track,
    "library.playlist": library_playlist,
    "track.artwork": track_artwork,
    "library.snapshots": library_snapshots,
    "library.dupes": library_dupes,
    "library.locations": library_locations,
    "library.folders": library_folders,
    "library.values": library_values,
}
WORK: dict[str, Callable[[Work, Params], JSONValue]] = {
    "plan.scan": plan_scan,
    "plan.import": plan_import,
    "plan.fix": plan_fix,
    "plan.merge": plan_merge,
    "plan.shift": plan_shift,
    "plan.relocate": plan_relocate,
    "plan.enrich": plan_enrich,
    "plan.export": plan_export,
    "plan.write_tags": plan_write_tags,
    "plan.rename": plan_rename,
    "plan.organize": plan_organize,
    "plan.edit": plan_edit,
    "plan.playlists": plan_playlists,
    "plan.folders": plan_folders,
    "plan.restore": plan_restore,
    "plan.apply": plan_apply,
    "track.waveform": track_waveform,
}
OPTIONAL: dict[str, Callable[[], bool]] = {"track.waveform": waveform.available}
"""Methods offered only when their optional dependencies are installed."""


def offered(name: str) -> bool:
    """Whether the method ``name`` can run here."""
    return name not in OPTIONAL or OPTIONAL[name]()
