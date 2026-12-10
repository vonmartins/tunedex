"""Planning metadata from MusicBrainz for tracks identified by their sound.

Enrichment is a source of its own, ``musicbrainz``, merged like imports: the first time
a track is enriched its normalized fields take MusicBrainz's values; afterwards a field
edited in tunedex wins and is reported as a conflict. Tracks are not linked to recordings
as import items are: duplicate files share a recording, and each is identified by its
sound on every run. The recording id is kept in ``unmapped["musicbrainz"]``.
"""

import dataclasses
import datetime
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tunedex.adapters.losses import display_name
from tunedex.enrich import EnrichError
from tunedex.enrich.acoustid import Lookup
from tunedex.enrich.mapping import NORMALIZED, first_release_date, map_recording
from tunedex.enrich.match import (
    MIN_SCORE,
    Disagreement,
    Identified,
    Mismatch,
    NotRecognized,
    Unlinked,
    Unresolved,
    identify,
)
from tunedex.enrich.release import resolve
from tunedex.enrich.service import Services
from tunedex.model.encoding import to_json
from tunedex.model.enrich import EnrichOutcome, EnrichState
from tunedex.model.track import Track
from tunedex.model.unmapped import JSONValue
from tunedex.planning.diff import diff_tracks
from tunedex.planning.model import FieldChange, FieldConflict, TrackChange
from tunedex.planning.relocating import report
from tunedex.sources.merge import FieldDisagreement, merge_fields
from tunedex.store import Store
from tunedex.store.operations import (
    ImportOperation,
    RecordEnrichState,
    RecordSourceValues,
    RegisterSource,
    UpdateImportedTrack,
)

SOURCE = "musicbrainz"
MISMATCHES_SHOWN = 20
Steps = Callable[[int, int], None]
"""Told how many of the tracks were done, and how many there are."""


@dataclass(frozen=True, slots=True, kw_only=True)
class EnrichPlan:
    operations: tuple[ImportOperation, ...]
    tracks: tuple[TrackChange, ...]
    conflicts: tuple[FieldConflict, ...]
    warnings: tuple[str, ...]


@dataclass
class _Outcomes:
    identified: list[Track] = dataclasses.field(default_factory=list[Track])
    unresolved: list[tuple[Track, Unresolved]] = dataclasses.field(
        default_factory=list[tuple[Track, Unresolved]]
    )
    not_recognized: list[Track] = dataclasses.field(default_factory=list[Track])
    unlinked: list[Track] = dataclasses.field(default_factory=list[Track])
    disagreements: list[tuple[Track, Disagreement]] = dataclasses.field(
        default_factory=list[tuple[Track, Disagreement]]
    )
    mismatches: list[tuple[Track, Mismatch]] = dataclasses.field(
        default_factory=list[tuple[Track, Mismatch]]
    )
    missing: list[Track] = dataclasses.field(default_factory=list[Track])
    albums_kept: dict[str, int] = dataclasses.field(default_factory=dict[str, int])
    """Albums of identified tracks that no MusicBrainz release matched, with track counts."""
    failed: list[tuple[Track, str]] = dataclasses.field(default_factory=list[tuple[Track, str]])


def carried_recording(track: Track) -> str | None:
    """A MusicBrainz recording id the track already carries, from beets or enrichment."""
    for source, key in ((SOURCE, "recording_id"), ("beets", "mb_trackid")):
        data = track.unmapped.get(source)
        if isinstance(data, dict):
            value = data.get(key)
            if isinstance(value, str) and value:
                return value
    return None


def plan_enrich(
    store: Store,
    services: Services,
    listed: Iterable[Track],
    *,
    now: datetime.datetime,
    steps: Steps | None = None,
) -> EnrichPlan:
    """Plan enriching the ``listed`` tracks. Changes nothing."""
    services.check()
    tracks = sorted(listed, key=lambda t: t.path)
    bases = store.source_values(SOURCE)
    outcomes = _Outcomes()
    operations: list[ImportOperation] = []
    changes: list[TrackChange] = []
    conflicts: list[FieldConflict] = []
    for done, track in enumerate(tracks, start=1):
        if steps is not None:
            steps(done - 1, len(tracks))
        path = Path(track.path_origin)
        if not path.exists():
            outcomes.missing.append(track)
            continue
        try:
            duration, fingerprint = services.fingerprint(path)
        except EnrichError as error:
            outcomes.failed.append((track, str(error)))
            state = EnrichState(outcome=EnrichOutcome.FAILED, tried_at=now, fingerprint=False)
            _record(track, state, operations, changes)
            continue
        found = services.lookup(duration, fingerprint)
        outcome = identify(
            found,
            duration=duration,
            title=track.title,
            carried_id=carried_recording(track),
            first_release=lambda rid: first_release_date(services.recording(rid)),
            artist=track.artist,
            file_name=path.stem,
        )
        match outcome:
            case Identified(recording_id, score):
                outcomes.identified.append(track)
                result = _enrich(track, services, recording_id, score, bases.get(track.id))
                merged, values, disagreements, album_kept, release_id = result
                state = _state(EnrichOutcome.RECOGNIZED, found, now, recording_id, release_id)
                if not state.same_as(track.enrich):
                    merged = dataclasses.replace(merged, enrich=state)
                if album_kept and track.album:
                    outcomes.albums_kept[track.album] = outcomes.albums_kept.get(track.album, 0) + 1
                conflicts.extend(
                    FieldConflict(
                        track_id=track.id,
                        path=track.path,
                        name=display_name(track),
                        field=d.field,
                        library_value=d.library_value,
                        file_value=d.source_value,
                    )
                    for d in disagreements
                )
                if merged != track:
                    operations.append(UpdateImportedTrack(merged, SOURCE, values))
                    fields = tuple(
                        FieldChange(f.field, f.before, f.after, SOURCE)
                        for f in diff_tracks(track, merged)
                    )
                    if fields:
                        changes.append(_change(track, fields))
                elif bases.get(track.id) != values:
                    operations.append(RecordSourceValues(track.id, SOURCE, values))
            case Unresolved():
                outcomes.unresolved.append((track, outcome))
                _record(track, _state(EnrichOutcome.AMBIGUOUS, found, now), operations, changes)
            case Unlinked():
                outcomes.unlinked.append(track)
                state = _state(EnrichOutcome.NOT_IN_MUSICBRAINZ, found, now)
                _record(track, state, operations, changes)
            case NotRecognized():
                outcomes.not_recognized.append(track)
                state = _state(EnrichOutcome.NOT_RECOGNIZED, found, now)
                _record(track, state, operations, changes)
            case Disagreement():
                outcomes.disagreements.append((track, outcome))
                state = _state(EnrichOutcome.ID_CONFLICT, found, now)
                _record(track, state, operations, changes)
            case Mismatch():
                outcomes.mismatches.append((track, outcome))
                _record(track, _state(EnrichOutcome.REJECTED, found, now), operations, changes)
    if steps is not None and tracks:
        steps(len(tracks), len(tracks))
    # Outcomes are reported with changes, or before anything was ever enriched; once
    # applied, a re-run of an unchanged library is quiet.
    report_all = bool(operations) or store.source(SOURCE) is None
    if operations:
        operations.insert(0, RegisterSource(SOURCE, now))
    return EnrichPlan(
        operations=tuple(operations),
        tracks=tuple(changes),
        conflicts=tuple(conflicts),
        warnings=tuple(_warnings(outcomes) if report_all else _failures(outcomes)),
    )


def _state(
    outcome: EnrichOutcome,
    found: Lookup,
    now: datetime.datetime,
    recording_id: str | None = None,
    release_id: str | None = None,
) -> EnrichState:
    """The state of a track AcoustID answered for: the best match, when good enough."""
    matched = found.best_id is not None and found.best_score >= MIN_SCORE
    return EnrichState(
        outcome=outcome,
        tried_at=now,
        acoustid_id=found.best_id if matched else None,
        acoustid_score=min(round(found.best_score, 6), 1.0) if matched else None,
        recording_id=recording_id,
        release_id=release_id,
    )


def _record(
    track: Track,
    state: EnrichState,
    operations: list[ImportOperation],
    changes: list[TrackChange],
) -> None:
    """Record ``state`` for a track whose tags stay, unless it is the one stored."""
    if state.same_as(track.enrich):
        return
    operations.append(RecordEnrichState(track.id, state))
    changes.append(_change(track, (FieldChange("enrich", track.enrich, state, SOURCE),)))


def _failures(outcomes: _Outcomes) -> list[str]:
    return [message for _track, message in outcomes.failed[:5]]


def _enrich(
    track: Track,
    services: Services,
    recording_id: str,
    score: float,
    base: dict[str, JSONValue] | None,
) -> tuple[Track, dict[str, JSONValue], list[FieldDisagreement], bool, str | None]:
    choice = resolve(
        services.recording(recording_id),
        track.album,
        services.search_recordings,
        services.recording,
    )
    release = None if choice.release is None else services.release(choice.release.id)
    mapped = map_recording(choice.recording, release, score=score)
    fields = tuple(name for name in NORMALIZED if name in mapped.fields)
    values: dict[str, JSONValue] = {name: to_json(mapped.fields[name]) for name in fields}
    if base is None:
        # First enrichment: normalize, as the plan shows every change before applying.
        updates: dict[str, Any] = {
            name: mapped.fields[name]
            for name in fields
            if getattr(track, name) != mapped.fields[name]
        }
        disagreements: list[FieldDisagreement] = []
    else:
        updates, disagreements = merge_fields(
            track, base, mapped.fields, fields, lambda _name, value: to_json(value)
        )
    if mapped.genre and not track.genre:
        updates["genre"] = mapped.genre
    unmapped = {**track.unmapped, SOURCE: mapped.unmapped}
    if unmapped != dict(track.unmapped):
        updates["unmapped"] = unmapped
    merged = dataclasses.replace(track, **updates) if updates else track
    release_id = None if release is None else release.id
    return merged, values, disagreements, choice.album_kept, release_id


def _change(track: Track, fields: tuple[FieldChange, ...]) -> TrackChange:
    return TrackChange(
        change="updated",
        track_id=track.id,
        path=track.path,
        name=display_name(track),
        fields=fields,
    )


def _warnings(outcomes: _Outcomes) -> list[str]:
    counts = [
        f"{len(outcomes.identified)} identified",
        f"{len(outcomes.unresolved)} unresolved",
        f"{len(outcomes.unlinked)} recognized but not in MusicBrainz",
        f"{len(outcomes.not_recognized)} not recognized",
        f"{len(outcomes.disagreements)} disagree with their MusicBrainz id",
        f"{len(outcomes.mismatches)} disagree with their tags",
        f"{len(outcomes.missing)} skipped (file missing)",
    ]
    warnings = [f"musicbrainz: {', '.join(counts)}"]
    for track, unresolved in outcomes.unresolved[:5]:
        options = "; ".join(
            f"{c.title} - {c.artist} ({round(c.duration or 0)} s)" for c in unresolved.candidates
        )
        warnings.append(f"unresolved {track.path}: {options}")
    for track, disagreement in outcomes.disagreements[:5]:
        warnings.append(
            f"{track.path}: carries MusicBrainz recording {disagreement.carried} but sounds like"
            f" {disagreement.found}; left unchanged"
        )
    for track, mismatch in outcomes.mismatches[:MISMATCHES_SHOWN]:
        found = mismatch.candidate
        own = " - ".join(v for v in (track.artist, track.title) if v) or Path(track.path).name
        warnings.append(
            f"{track.path}: sounds like {found.artist} - {found.title}, but its tags say {own};"
            " left unchanged"
        )
    if len(outcomes.mismatches) > MISMATCHES_SHOWN:
        hidden = len(outcomes.mismatches) - MISMATCHES_SHOWN
        warnings.append(f"… and {hidden} more tracks that disagree with their tags")
    if outcomes.albums_kept:
        warnings.append(_albums_kept(outcomes.albums_kept))
    warnings.extend(
        report(outcomes.unlinked, "tracks are recognized by AcoustID but not linked to MusicBrainz")
    )
    warnings.extend(report(outcomes.not_recognized, "tracks are not recognized by AcoustID"))
    warnings.extend(report(outcomes.missing, "tracks were skipped because their files are missing"))
    warnings.extend(_failures(outcomes))
    return warnings


ALBUMS_SHOWN = 10


def _albums_kept(albums: dict[str, int]) -> str:
    ordered = sorted(albums.items(), key=lambda item: (-item[1], item[0].casefold()))
    shown = ", ".join(f"{album!r} ({count})" for album, count in ordered[:ALBUMS_SHOWN])
    if len(ordered) > ALBUMS_SHOWN:
        shown += f" and {len(ordered) - ALBUMS_SHOWN} more"
    return f"albums not found in MusicBrainz, album fields kept: {shown}"
